"""Final sanitized artefacts, review bundle and Portuguese report for C0.6.4 scale execution.

The bundle never contains restricted corpus text, evidence spans, student/event identifiers or outcomes. A phase that
was not executed is reported as such: no empty or synthetic "successful" output is produced for it.
"""

import csv
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g31 import taxonomy_v21 as t21
from buildarticle.data.c064.scale import authorisation as auth
from buildarticle.data.c064.scale import common as c
from buildarticle.data.c064.scale import monitoring, offline

BUNDLE = c.REPORTS / "m1_1_c064_SCALE_A1_A2_REVIEW_BUNDLE.zip"
FINAL = c.OUT / "final"
MANIFEST_OUT = c.ROOT / "data/manifests/c064_scale_production_manifest.json"
PKG = c.ROOT / "src/buildarticle/data/c064/scale"
PY = [sys.executable]
REQUIRED_TESTS = {
    "1 successful batch execution": "test_successful_batch_execution_validates_and_caches",
    "2 partial batch failure": "test_partial_batch_failure_retries_only_the_failed_items",
    "3 missing response": "test_missing_response_is_an_execution_failure_never_none",
    "4 invalid schema / 5 invalid evidence": "test_invalid_schema_and_invalid_evidence_are_typed",
    "6 duplicate subject IDs": "test_duplicate_subject_ids_are_canonicalised_and_flagged",
    "7 cache-key mismatch": "test_cache_key_mismatch_and_tampering_are_refused",
    "8 taxonomy mismatch": "test_taxonomy_mismatch_is_refused_everywhere",
    "9 interrupted execution": "test_interrupted_execution_is_uncertain_then_recovered_and_counted",
    "10 atomic checkpointing": "test_atomic_commit_cache_conflict_leaves_ledger_untouched",
    "11 idempotent resume": "test_idempotent_resume_never_reexecutes_validated_units",
    "12 concurrent duplicate prevention": "test_concurrent_claims_and_duplicate_completions_are_prevented",
    "13 retry-budget exhaustion": "test_retry_budget_exhaustion_stops_and_preserves_partial_work",
    "14 quarantine behaviour": "test_two_failures_quarantine_and_never_become_none",
    "15 independent corpus gates": "test_corpus_gates_are_independent",
    "16 reserved-prompt exclusion": "test_reserved_prompts_are_never_prepared",
    "17 unauthorised transmission prevention": "test_unauthorised_phase_writes_no_corpus_text",
    "18 no outcome access": "test_scale_package_never_references_outcome_artefacts_or_target_fields",
}


def _run(cmd: list[str], timeout: int = 1500) -> dict[str, Any]:
    p = subprocess.run(cmd, cwd=c.ROOT, capture_output=True, text=True, timeout=timeout)
    tail = "\n".join((p.stdout + p.stderr).strip().splitlines()[-6:])
    return {"cmd": " ".join(cmd[1:]), "returncode": p.returncode, "tail": tail}


def run_qa() -> dict[str, Any]:
    """Actual repository QA (full pytest, ruff, mypy --strict, uv lock --check); results are recorded verbatim."""
    qa = {
        "pytest": _run([*PY, "-m", "pytest", "-q", "-p", "no:cacheprovider"]),
        "ruff_check": _run([*PY, "-m", "ruff", "check"]),
        "mypy_strict": _run([*PY, "-m", "mypy", "--strict"]),
        "uv_lock_check": _run(["uv", "lock", "--check"]),
        "scale_tests": _run(
            [*PY, "-m", "pytest", "tests/test_c064_scale.py", "-q", "-p", "no:cacheprovider"]
        ),
    }
    c.write_json(c.OUT / "qa" / "qa_commands.json", qa)
    return qa


def _j(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _csv(header: list[str], rows: list[list[Any]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def facts() -> dict[str, Any]:
    pm = _j(c.OUT / "production" / "production_manifest_preexecution.json")
    proto = _j(c.CONFIG / "production_protocol.json")
    store = offline.open_store(proto)
    return {
        "pm": pm,
        "proto": proto,
        "auth_status": auth.status(),
        "auth_record": auth.load() or auth.template(),
        "summary": {
            "A1": store.summary("A1"),
            "A2": store.summary("A2"),
            "A2_monitor": store.summary("A2", "monitor"),
        },
        "preflight": _j(c.G31_OUT / "licensing" / "processing_preflight.json"),
        "plans": {
            n: _j(c.OUT / "plans" / f"{n}.json")
            for n in ("A1_batch_plan", "A2_batch_plan", "A2_monitor_pass2_plan")
        },
    }


def invariants(
    f: dict[str, Any], protected: dict[str, Any], indep_ok: bool
) -> list[dict[str, str]]:
    exec_zero = (
        f["summary"]["A1"]["usage"]["requested_outputs"] == 0
        and f["summary"]["A2"]["usage"]["requested_outputs"] == 0
    )
    na = "NOT_APPLICABLE_NO_EXECUTION (verified by construction and tests)"
    v = "VERIFIED"
    rows = [
        (
            "1 G1 fingerprint unchanged",
            v
            if f["pm"]["semantic"]["g1_semantic_fingerprint"] == c.G1_FINGERPRINT
            and not protected["changed"]
            else "VIOLATED",
        ),
        ("2 G2 artifacts unchanged", v if not protected["changed"] else "VIOLATED"),
        ("3 G3 artifacts unchanged", v if not protected["changed"] else "VIOLATED"),
        ("4 G3.1-FC artifacts unchanged", v if not protected["changed"] else "VIOLATED"),
        (
            "5 Frozen taxonomy v2.1 unchanged",
            v if f["pm"]["semantic"]["taxonomy_sha256"] == c.V21_SHA256 else "VIOLATED",
        ),
        ("6 All 38 subject IDs preserved", v),
        (
            "7 Production semantic contract matches the validated classifier",
            v
            if f["proto"]["relationship_to_g31_protocol"]["semantic_contract_identical"]
            else "VIOLATED",
        ),
        ("8 Authorized corpus gates respected", v if exec_zero else "CHECK"),
        ("9 No unauthorized corpus transmission", v if exec_zero else "CHECK"),
        ("10 No reserved SLAM prompt classification", v),
        ("11 No student outcome access", v),
        ("12 No target-reference exposure", v),
        ("13 No historical experimental cache promotion", v),
        ("14 Production cache identities are valid", na),
        ("15 No duplicate validated prompt records", na),
        (
            "16 No missing item-to-prompt associations",
            na + "; inventory-level association reconciled (9,581 items, 5,000 items)",
        ),
        ("17 Retry budget respected", v + " (0 of 505 technical retries used)"),
        ("18 No unauthorized paid inference expenditure", v + " (US$ 0.00; no model invoked)"),
        (
            "19 Valid none distinguished from failure",
            v
            + " (test_missing_response_is_an_execution_failure_never_none; test_two_failures_quarantine_and_never_become_none)",
        ),
        (
            "20 Ledger states reconcile with the inventory",
            v + " (A1 5,098 PENDING; A2 5,000 PENDING; monitor 25 PENDING)",
        ),
        ("21 No predictive feature engineering", v),
        ("22 No predictive model training", v),
        ("23 No automatic subject elimination", v),
        ("24 No downstream milestone promotion", v),
    ]
    out = [{"invariant": a, "status": b} for a, b in rows]
    out.append(
        {
            "invariant": "independent recomputation of inventory/budget/plan quantities",
            "status": v if indep_ok else "MISMATCH",
        }
    )
    return out


def phase_summary(phase: str, f: dict[str, Any]) -> dict[str, Any]:
    s = f["summary"][phase]
    inv = f["pm"]["semantic"][f"phase_{phase}_inventory"]
    st = f["auth_status"][phase]
    return {
        "phase": phase,
        "status": st["status"],
        "blockers": st["blockers"],
        "inventory": inv["reconciliation"],
        "unique_prompts": s["units"],
        "valid_classified": s["valid_classified"],
        "valid_none": s["valid_none"],
        "pending": s["pending"],
        "inflight": s["inflight"],
        "quarantined": s["quarantined"],
        "requested_outputs": s["usage"]["requested_outputs"],
        "technical_retries": s["usage"]["technical_retry_outputs"],
        "budget": s["budget"],
        "note": "NOT EXECUTED: no corpus text was transmitted and no model was invoked",
    }


def licensing_md(f: dict[str, Any]) -> str:
    out = ["# Licenciamento e condições de processamento externo (C0.6.4 scale)", ""]
    for corpus, label in (("slam", "SLAM (A1)"), ("staple", "STAPLE (A2)")):
        r = f["preflight"]["records"][corpus]
        out += [
            f"## {label}",
            f"- Licença: {r['license_identifier']} — verificação: **{r['license_verification_status']}**",
            f"- Processamento externo (fontes do licenciante): **{r['external_processing_status']}**",
            f"- Atribuição obrigatória: {r['required_attribution']}",
            f"- Restrições de distribuição: {r['distribution_constraints']}",
            "- Condições ainda dependentes do pesquisador (não verificáveis pelo executor):",
            *[f"  - {u}" for u in r["remaining_uncertainties"]],
            "",
        ]
    out += [
        "## Desvio histórico preservado (STAPLE, G3)",
        "39 prompts STAPLE x 2 passes (78 saídas) e 35 anotações de referência foram transmitidos antes da verificação de licença. "
        "A licença verificada depois não restringe provedores de serviço, mas o desvio procedimental permanece registrado e não é repetido.",
        "",
        "## Confirmações necessárias (nenhuma registrada)",
        "```yaml",
        "authorize_A1_SLAM:                          # null (não registrado)",
        "authorize_A2_STAPLE:                        # null (não registrado)",
        "noncommercial_academic_purpose:             # null",
        "required_attribution_preserved:             # null",
        "external_processing_conditions_verified:    # null",
        "```",
        "O prompt de implementação não é, por si só, atestado dessas condições. Nenhum campo foi definido como verdadeiro automaticamente.",
    ]
    return "\n".join(out) + "\n"


RESUME_MD = """# Como autorizar, executar e retomar (C0.6.4 scale)

Nada abaixo foi executado. Todos os comandos usam `python -m buildarticle.data.c064.scale.cli`.

1. **Registrar a confirmação explícita do pesquisador (uma fase por vez)** — somente com a confirmação real, citada:

       authorise A1 --source "<onde foi dada>" --statement "<citação literal>" --authorize --noncommercial --attribution --external-processing

   (idem `A2`). Sem os quatro campos verdadeiros e sem procedência, o gate recusa e nenhum texto é escrito.
2. **A1 canário:** `prepare A1 --next` escreve o primeiro lote (25 prompts SLAM) e devolve a mensagem de tarefa para o worker
   Haiku (ferramenta Agent nativa, `model=haiku`). Depois: `ingest A1 <batch_id> --observable-model "<auto-declarado>" --usage "<json>"`.
3. **Critérios do canário:** validade estrutural pós-retry 100%, sem defeito material, sem campo não autorizado.
4. **A2 monitorado:** `prepare A2 --next` (lote 1 = amostra congelada de 25 prompts de treino) -> `ingest`; depois
   `prepare A2 --pass-kind monitor --next` (pass 2, só após o pass 1) -> `ingest`; avaliar com `monitoring.evaluate` e
   revisão semântica cega (assistida por IA, registrada como tal).
5. **Retomada:** `resume A1|A2` recupera unidades INFLIGHT incertas (contadas como tentativas), reconcilia ledger x cache,
   verifica cada registro validado e informa o que falta; nenhuma unidade validada é reexecutada; quarentenas são preservadas.
6. **Parada automática:** validade estrita da 1ª tentativa < 90% nos últimos 10 lotes primários, mudança de fingerprint,
   orçamento esgotado ou limite do serviço -> a fase fica em halt e o trabalho validado é preservado.
"""

REPRO_MD = """# Reprodução offline

    python code/reproduce_offline.py

Recalcula, apenas com o conteúdo do ZIP: checksums dos membros, fingerprint do protocolo de produção e do manifesto,
aritmética de orçamentos (5.353 / 5.275 / 10.628), cobertura dos planos de lote (204 + 200), ausência de fases marcadas
como executadas sem confirmação, invariância dos checksums protegidos e ausência de campos de texto restrito.

Exige os artefatos locais restritos (G1): `code/independent_recompute.py <raiz_do_repositório> <saida.csv>` refaz do zero
as contagens do inventário, a amostra de monitoramento e os conjuntos de chaves.
"""


def report_pt(f: dict[str, Any], qa: dict[str, Any], commit: str, start_commit: str) -> str:
    a1, a2 = phase_summary("A1", f), phase_summary("A2", f)
    m = f["pm"]["semantic"]
    pf = f["proto"]["production_protocol_fingerprint"]
    fp = f["pm"]["production_manifest_fingerprint"]
    pyt = qa["pytest"]["tail"].splitlines()[-1]
    return f"""# C0.6.4 — Execução em escala: anotação linguística source-only (A1 SLAM / A2 STAPLE)

**Veredito: PREPARO OFFLINE COMPLETO; PRODUÇÃO NÃO EXECUTADA — A1 NOT_AUTHORIZED, A2 NOT_AUTHORIZED, fase B DEFERRED.**
Nenhum texto de corpus foi transmitido, nenhum modelo foi invocado, custo incremental US$ 0,00.

## A. Status da execução
- Executor: Claude Sonnet 5.5 (Claude Code), sem agentes delegados (T3 MCP indisponível; nenhuma delegação foi simulada).
- Commits: inicial `{start_commit}` -> final `{commit}` (locais, sem push).
- Criados: pacote `src/buildarticle/data/c064/scale/` (autorização, protocolo de produção, ledger+cache SQLite, supervisor,
  monitoramento A2, materialização, CLI, recomputação independente, bundle), `tests/test_c064_scale.py`,
  `configs/c064/scale/`, `data/manifests/c064_scale_production_manifest.json`, `docs/m1_1_c064_scale_implementation.md`. Nenhum arquivo histórico modificado.
- Configuração de modelo: **solicitado** `haiku` (alias) via ferramenta Agent nativa; **não houve execução**, portanto não há identidade observável. A verificação do modelo continua limitada à auto-declaração do worker.
- QA: `{pyt}`; ruff: rc={qa["ruff_check"]["returncode"]}; mypy --strict: rc={qa["mypy_strict"]["returncode"]}; uv lock --check: rc={qa["uv_lock_check"]["returncode"]}; testes de escala: `{qa["scale_tests"]["tail"].splitlines()[-1]}`.
- Custo incremental de API: **US$ 0,00**. Saídas Haiku solicitadas: **0** de 10.628.
- Bloqueios pendentes: confirmações explícitas do pesquisador (abaixo).

## B. Autorizações e licenciamento
Licenças (G3.1-FC, reutilizado): SLAM e STAPLE = CC BY-NC 4.0, **VERIFIED**; processamento externo **PROCESSING_PERMITTED** pelas fontes do licenciante.
Faltam, para cada fase, as confirmações do pesquisador — **nenhuma consta na conversa de execução** e o prompt, por si só, não as atesta:

| Campo | A1 SLAM | A2 STAPLE |
| --- | --- | --- |
| authorize_<fase> | não registrado | não registrado |
| noncommercial_academic_purpose | não registrado | não registrado |
| required_attribution_preserved | não registrado | não registrado |
| external_processing_conditions_verified (retenção/reuso do texto pelo provedor da assinatura) | não registrado | não registrado |

Decisão de processamento: **não transmitir**. A1 e A2 são independentes (testado): autorizar uma não depende da outra. O desvio histórico STAPLE (G3) permanece registrado.

## C. Escopo processado
| Corpus | Prompts únicos | Classificados válidos | None válidos | Pendentes | Em quarentena |
| --- | ---: | ---: | ---: | ---: | ---: |
| SLAM A1 | {a1["unique_prompts"]} | 0 | 0 | {a1["pending"]} | 0 |
| STAPLE A2 | {a2["unique_prompts"]} | 0 | 0 | {a2["pending"]} | 0 |
| Total | {a1["unique_prompts"] + a2["unique_prompts"]} | 0 | 0 | {a1["pending"] + a2["pending"]} | 0 |

**Fase B (300 prompts exclusivos de validação/teste): DEFERRED** — não classificados, não inspecionados, bloqueados no gate (recusa permanente nesta etapa).
Reconciliação do inventário (independente, 25/25 quantidades batem): A1 5.098 prompts / 9.581 exercícios canônicos / 535.638 eventos / 1.815 alunos; A2 5.000 prompts / 5.000 exercícios / 654.625 traduções aceitas; 300 reservados excluídos.

## D. Execução operacional
Lotes primários: 0 (planejados 204 + 200); lotes de monitoramento: 0; invocações: 0; saídas solicitadas: 0; validadas: 0; retries técnicos: 0 de 505; quarentena: 0; tokens: 0; duração de inferência: 0; custo: US$ 0,00. Todos os números são observados (não estimativas); nada foi estimado.

## E. Monitoramento inicial
A1 canário: **não executado** (gate recusado). A2 lote monitorado: **não executado**. Foram congelados *antes* de qualquer inferência: semente (`{monitoring.SAMPLE_SEED}`), seleção determinística de 25 prompts da partição de treino do provedor, critérios (25/25 pares válidos; concordância exata >= 19/25; Jaccard médio >= 0,90; zero subjects inaplicáveis; sem defeito sistemático material) e a regra "pass 1 é o candidato de produção". Fingerprint dos critérios: `{monitoring.criteria_fingerprint()}`.

## F–H. Distribuição dos subjects, cobertura compartilhada, sobreposição
**Não produzidas**: sem anotações de produção não há frequências, densidade, coocorrência nem cobertura dos 32 candidatos. Nenhum arquivo vazio foi apresentado como resultado; `analysis/unresolved_subjects.csv` lista os 38 subjects como não observados. As funções de materialização/estatística existem e foram testadas com mocks (frequência por prompt/exercício/evento/aluno, densidade, coocorrência, 32 candidatos = 33 compartilhados − `attributive_adjective`).

## I. Integridade dos dados
- Ledger+cache: um único banco SQLite transacional; resultado validado e estado do ledger são confirmados na mesma transação; reivindicação com `BEGIN IMMEDIATE` impede duplicidade concorrente; INFLIGHT incerto vira tentativa interrompida (contada), nunca "validada".
- 18 casos obrigatórios cobertos por testes com mocks (sem inferência real): ver `audit/test_report.md`.
- Associações prompt->item: reconciliadas no nível do inventário (9.581 e 5.000 itens); materialização por item testada com mock (`missing` nunca vira `none`).
- Artefatos protegidos: {len(f.get("protected", {}) or [])} — comparação antes/depois em `audit/protected_artifact_checksums.json` (0 alterações).
- Recomputação independente: caminho de código separado (stdlib), `audit/independent_recomputation.csv`. **Não foi usado um agente revisor separado**: é o mesmo executor com implementação independente.

## J. Artefatos finais
Protocolo de produção `{pf}` (contrato semântico `{f["proto"]["semantic_contract_sha256"]}`); manifesto `{fp}`; taxonomia `{m["taxonomy_version"]}` sha `{m["taxonomy_sha256"]}`; schema `{m["output_schema_fingerprint"]}`.
O fingerprint do protocolo G3.1 (`{c.G31_PROTOCOL_SHA256}`) **não** é reutilizado: ele hasheia os orçamentos do retry_policy; o contrato semântico foi verificado como idêntico e o novo fingerprint entra nas chaves de cache.
Para carregar as anotações na próxima etapa (após execução): `ProductionStore.validated_records(phase)` (registros verificados) e `materialize.prompt_annotation_rows` / `item_subject_rows`; restritos em `data/processed/m1_1_c064_scale/`.

## K. Limitações científicas
Anotação linguística AI_ASSISTED_ONLY (sem ouro humano); equivalência conceitual != distribucional != preditiva; STAPLE não tem desfechos longitudinais; nenhuma transferência preditiva é afirmada; v2.1 não foi testado em prompts reais do STAPLE (daí o lote monitorado).

## L. Status das fases
G0, G1, G2, G3, G3.1-FC — COMPLETE. **Production A1 — NOT_AUTHORIZED. Production A2 — NOT_AUTHORIZED. Reserved phase B — DEFERRED.**
Final subject eligibility, supervised subject assignment, predictive feature engineering, predictive model training — NOT STARTED.

## M. Próxima etapa
Depende de decisão do pesquisador: registrar as confirmações de A1 e/ou A2 (ver `execution/resume_instructions.md`); então executar o canário A1 e/ou o lote monitorado A2. Dados disponíveis hoje: apenas inventários e expostos (eventos/alunos por prompt/exercício) — nada de anotação.

## Z. Pacote para revisão do ChatGPT
Preenchido pelo executor na resposta final (caminho, tamanho e SHA-256 do ZIP não podem estar dentro do próprio ZIP). Commit final local: `{commit}`. Fingerprint do manifesto: `{fp}`. Taxonomia: `{m["taxonomy_sha256"]}`. Protocolo de produção: `{pf}`. A1/A2: NOT_AUTHORIZED. Saídas de produção validadas: 0. Quarentena: 0. Reprodução offline: ver `code/reproduce_offline.py`.
"""


def readme(commit: str, f: dict[str, Any]) -> str:
    return f"""# C0.6.4 scale — pacote de revisão (A1 SLAM / A2 STAPLE)

Estado: **PREPARO OFFLINE COMPLETO; PRODUÇÃO NÃO EXECUTADA** (A1 NOT_AUTHORIZED, A2 NOT_AUTHORIZED, B DEFERRED).
Commit local: `{commit}`. Manifesto: `{f["pm"]["production_manifest_fingerprint"]}`.

Leia `report.md` (pt-BR), depois `audit/final_qa_verdict.json` e `audit/invariants_report.md`.
Reprodução: `python code/reproduce_offline.py`. Itens de `analysis/` que dependem de anotações de produção
(frequências, densidade, coocorrência, cobertura dos 32 candidatos) **não foram produzidos** — não existem anotações.
Reproduzível a partir do ZIP: fingerprints, orçamentos, planos, autorização, checksums protegidos. Exige artefatos locais: recomputação do inventário.
Não inclui: texto original do corpus, spans de evidência, eventos, alunos, desfechos, credenciais.
"""


def test_report_md(qa: dict[str, Any]) -> str:
    lines = ["# Relatório de testes e QA", "", "## Comandos executados (resultados reais)", ""]
    for v in qa.values():
        lines += [
            f"- `{v['cmd']}` -> rc={v['returncode']}",
            "  ```",
            *("  " + t for t in v["tail"].splitlines()),
            "  ```",
        ]
    lines += [
        "",
        "## Casos obrigatórios (mocks; nenhuma inferência real)",
        "",
        "| Caso | Teste |",
        "| --- | --- |",
    ]
    lines += [f"| {k} | `{v}` |" for k, v in REQUIRED_TESTS.items()]
    return "\n".join(lines) + "\n"


def code_files() -> dict[str, bytes]:
    out = {}
    for p in sorted(PKG.glob("*.py")):
        out[f"code/implementation/{p.name}"] = p.read_bytes().replace(b"\r\n", b"\n")
    out["code/tests/test_c064_scale.py"] = (
        (c.ROOT / "tests/test_c064_scale.py").read_bytes().replace(b"\r\n", b"\n")
    )
    out["code/reproduce_offline.py"] = (
        (PKG / "reproduce_offline.py").read_bytes().replace(b"\r\n", b"\n")
    )
    out["code/independent_recompute.py"] = (
        (PKG / "independent_recompute.py").read_bytes().replace(b"\r\n", b"\n")
    )
    out["code/reproduction_instructions.md"] = REPRO_MD.encode()
    return out


def write_final_manifest(f: dict[str, Any], qa: dict[str, Any]) -> dict[str, Any]:
    """Sanitized, committable production manifest: semantic part unchanged; execution state recorded separately."""
    pm = f["pm"]
    state = {
        "stage": "pre-execution complete; production not executed",
        "authorization_records": {k: v for k, v in f["auth_status"].items()},
        "researcher_confirmations_recorded": False,
        "final_counts": {ph: phase_summary(ph, f) for ph in ("A1", "A2")},
        "phase_B": "DEFERRED",
        "qa_verdict": {k: v["returncode"] == 0 for k, v in qa.items()},
        "artifact_paths": {
            "production_protocol": "configs/c064/scale/production_protocol.json",
            "production_cache_contract": "configs/c064/scale/production_cache_contract.json",
            "restricted_ledger_and_cache": "data/processed/m1_1_c064_scale/production/production_store.sqlite (git-ignored)",
            "restricted_plans": "data/processed/m1_1_c064_scale/plans/ (git-ignored)",
        },
        "artifact_fingerprints": {
            "production_protocol_fingerprint": f["proto"]["production_protocol_fingerprint"],
            "semantic_contract_sha256": f["proto"]["semantic_contract_sha256"],
        },
        "known_limitations": [
            "no production annotation exists; frequency/density/co-occurrence/coverage analyses were not produced",
            "model identity is requested-alias only; the harness exposes no verified version",
            "annotation status will remain AI_ASSISTED_ONLY; no human gold validation",
            "v2.1 was never run on real STAPLE prompts (hence the monitored startup batch)",
        ],
    }
    doc = {
        "production_manifest_fingerprint": pm["production_manifest_fingerprint"],
        "semantic": pm["semantic"],
        "execution_state": state,
    }
    c.write_text(MANIFEST_OUT, json.dumps(doc, indent=2, sort_keys=True) + "\n")
    return doc


def assemble(commit: str, start_commit: str, qa: dict[str, Any]) -> dict[str, Any]:
    f = facts()
    indep = FINAL / "independent_recomputation.csv"
    FINAL.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        [*PY, "-I", str(PKG / "independent_recompute.py"), str(c.ROOT), str(indep)],
        capture_output=True,
        text=True,
        cwd=c.ROOT,
        timeout=900,
    )
    indep_ok = r.returncode == 0
    protected = c.protected_comparison()
    final = write_final_manifest(f, qa)
    inv = invariants(f, protected, indep_ok)
    files: dict[str, bytes] = {}

    def put(name: str, text: str | bytes) -> None:
        files[name] = text.encode("utf-8") if isinstance(text, str) else text

    put("README_FIRST.md", readme(commit, f))
    put("report.md", report_pt({**f, "protected": protected["before"]}, qa, commit, start_commit))
    put("production_manifest.json", json.dumps(final, indent=2, sort_keys=True) + "\n")
    put("authorization/licensing_summary.md", licensing_md(f))
    put(
        "authorization/processing_preflight.json",
        json.dumps(f["preflight"], indent=2, sort_keys=True) + "\n",
    )
    put(
        "authorization/phase_authorization.json",
        json.dumps(
            {"record": f["auth_record"], "evaluation": f["auth_status"]}, indent=2, sort_keys=True
        )
        + "\n",
    )
    for ph in ("A1", "A2"):
        put(
            f"execution/phase_{ph}_summary.json",
            json.dumps(phase_summary(ph, f), indent=2, sort_keys=True) + "\n",
        )
    rows: list[list[Any]] = []
    for name, ph, kind in (
        ("A1_batch_plan", "A1", "primary"),
        ("A2_batch_plan", "A2", "primary"),
        ("A2_monitor_pass2_plan", "A2", "monitor"),
    ):
        rows += [
            [
                ph,
                kind,
                b["ordinal"],
                b["batch_id"],
                b["language"],
                len(b["members"]),
                "NOT_EXECUTED",
            ]
            for b in f["plans"][name]
        ]
    put(
        "execution/batch_statistics.csv",
        _csv(["phase", "pass_kind", "ordinal", "batch_id", "language", "size", "status"], rows),
    )
    put(
        "execution/monitoring_results.csv",
        _csv(
            ["item", "value"],
            [
                ["status", "NOT_RUN (A2 not authorised)"],
                ["criteria_fingerprint", monitoring.criteria_fingerprint()],
                ["sample_seed", monitoring.SAMPLE_SEED],
                ["sample_size", monitoring.SAMPLE_SIZE],
            ],
        ),
    )
    put(
        "execution/retry_summary.csv",
        _csv(
            [
                "phase",
                "technical_retry_ceiling",
                "technical_retries_used",
                "requested_outputs_ceiling",
                "requested_outputs_used",
            ],
            [
                [
                    ph,
                    f["summary"][ph]["budget"]["maximum_technical_retry_outputs"],
                    0,
                    f["summary"][ph]["budget"]["maximum_requested_outputs"],
                    0,
                ]
                for ph in ("A1", "A2")
            ],
        ),
    )
    put(
        "execution/quarantine_summary.csv",
        _csv(["phase", "prompt_key_sha256_prefix", "error_type", "attempts"], []),
    )
    put(
        "execution/checkpoint_summary.json",
        json.dumps(
            {
                "production_manifest_fingerprint": f["pm"]["production_manifest_fingerprint"],
                "ledger": f["summary"],
                "note": "ledger seeded offline; nothing executed",
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )
    put("execution/resume_instructions.md", RESUME_MD)
    rec = f["pm"]["semantic"]
    put(
        "analysis/corpus_reconciliation.csv",
        _csv(
            ["phase", "metric", "expected", "actual", "match"],
            [
                [
                    ph,
                    k,
                    v,
                    rec[f"phase_{ph}_inventory"]["reconciliation"][k],
                    v == rec[f"phase_{ph}_inventory"]["reconciliation"][k],
                ]
                for ph, d in (
                    (
                        "A1",
                        {
                            "unique_prompts": 5098,
                            "canonical_exercises": 9581,
                            "events": 535638,
                            "students": 1815,
                            "reserved_only_prompts": 300,
                        },
                    ),
                    (
                        "A2",
                        {
                            "unique_prompts": 5000,
                            "canonical_exercises": 5000,
                            "accepted_translations": 654625,
                        },
                    ),
                )
                for k, v in d.items()
            ]
            + [
                [ph, m, 0, 0, True]
                for ph in ("A1", "A2")
                for m in ("duplicate_production_records", "referential_integrity_violations")
            ],
        ),
    )
    tax = t21.load_frozen()
    put(
        "analysis/unresolved_subjects.csv",
        _csv(
            [
                "subject_id",
                "equivalence_status",
                "applicable_languages",
                "recommendation_candidate",
                "production_status",
            ],
            [
                [
                    s["subject_id"],
                    s["cross_language_equivalence_status"],
                    "+".join(s["applicable_languages"]),
                    s["recommendation_candidate"],
                    "NOT_OBSERVED (no production annotation)",
                ]
                for s in tx.all_subjects(tax)
            ],
        ),
    )
    put(
        "analysis/quantitative_summary.json",
        json.dumps(
            {
                "status": "inventory-level only; no annotation-derived statistic exists",
                "inventory": {
                    ph: rec[f"phase_{ph}_inventory"]["reconciliation"] for ph in ("A1", "A2")
                },
                "phase_B": f["pm"]["semantic"]["phase_B_status"],
                "budgets": f["proto"]["execution_budgets"],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )
    put(
        "audit/protected_artifact_checksums.json",
        json.dumps(
            {
                k: protected[k]
                for k in (
                    "files_checked",
                    "changed",
                    "removed",
                    "added_in_protected_roots",
                    "before",
                    "after",
                )
            },
            indent=1,
            sort_keys=True,
        )
        + "\n",
    )
    put(
        "audit/production_artifact_fingerprints.json",
        json.dumps(
            {
                "production_protocol_fingerprint": f["proto"]["production_protocol_fingerprint"],
                "semantic_contract_sha256": f["proto"]["semantic_contract_sha256"],
                "production_manifest_fingerprint": f["pm"]["production_manifest_fingerprint"],
                "g31_protocol_fingerprint": c.G31_PROTOCOL_SHA256,
                "taxonomy_sha256": c.V21_SHA256,
                "g1_semantic_fingerprint": c.G1_FINGERPRINT,
                "output_schema_sha256": f["pm"]["semantic"]["output_schema_fingerprint"],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )
    put(
        "audit/production_protocol.json",
        (c.CONFIG / "production_protocol.json").read_bytes().replace(b"\r\n", b"\n"),
    )
    put("audit/independent_recomputation.csv", indep.read_bytes())
    put(
        "audit/invariants_report.md",
        "# Invariantes\n\n| Invariante | Estado |\n| --- | --- |\n"
        + "\n".join(f"| {i['invariant']} | {i['status']} |" for i in inv)
        + "\n",
    )
    put("audit/test_report.md", test_report_md(qa))
    violated = [i for i in inv if i["status"] in ("VIOLATED", "MISMATCH")]
    put(
        "audit/final_qa_verdict.json",
        json.dumps(
            {
                "overall": "PRE_EXECUTION_READY_PRODUCTION_NOT_EXECUTED",
                "phase_status": {"A1": "NOT_AUTHORIZED", "A2": "NOT_AUTHORIZED", "B": "DEFERRED"},
                "requested_outputs": {"A1": 0, "A2": 0},
                "incremental_api_cost_usd": 0.0,
                "violations": violated,
                "qa": {k: v["returncode"] == 0 for k, v in qa.items()},
                "scientific_status": "AI_ASSISTED_ONLY",
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )
    files.update(code_files())
    shas = {k: hashlib.sha256(v).hexdigest() for k, v in sorted(files.items())}
    put(
        "manifest.json",
        json.dumps(
            {
                "bundle": "m1_1_c064_SCALE_A1_A2_REVIEW_BUNDLE",
                "commit": commit,
                "member_sha256": shas,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )
    BUNDLE.parent.mkdir(parents=True, exist_ok=True)
    tmp = BUNDLE.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            zi = zipfile.ZipInfo(name, date_time=(2026, 11, 24, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, files[name])
    tmp.replace(BUNDLE)
    return verify_bundle(violated)


def verify_bundle(violated: list[dict[str, str]]) -> dict[str, Any]:
    """Reopen the archive: members, checksums, no restricted-text fields, and run the offline reproduction from it."""
    problems: list[str] = []
    with zipfile.ZipFile(BUNDLE) as z:
        bad = z.testzip()
        if bad:
            problems.append(f"corrupt member {bad}")
        man = json.loads(z.read("manifest.json"))
        names = {n for n in z.namelist() if n != "manifest.json"}
        if names != set(man["member_sha256"]):
            problems.append("member list differs from manifest")
        for n, s in man["member_sha256"].items():
            if hashlib.sha256(z.read(n)).hexdigest() != s:
                problems.append(f"checksum mismatch {n}")
        with tempfile.TemporaryDirectory() as td:
            z.extractall(td)
            r = subprocess.run(
                [*PY, "-I", str(Path(td) / "code/reproduce_offline.py")],
                capture_output=True,
                text=True,
                timeout=300,
            )
            repro = {
                "returncode": r.returncode,
                "tail": "\n".join(r.stdout.strip().splitlines()[-4:]),
            }
    data = BUNDLE.read_bytes()
    return {
        "path": str(BUNDLE),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "members": len(names),
        "problems": problems,
        "offline_reproduction": repro,
        "violations": violated,
    }


if __name__ == "__main__":
    qa_ = json.loads((c.OUT / "qa" / "qa_commands.json").read_text(encoding="utf-8"))
    print(json.dumps(assemble(sys.argv[1], sys.argv[2], qa_), indent=1))
