# M1.1 C0.6.4 / Scale — Anotação source-only em escala de produção (implementação)

Especificação: página Notion *C0.6.4 — Single-Direction Dataset Audit & Source-Only Labeling*, seção 15 (execução em escala).
G0–G3.1-FC são baselines imutáveis (SHA-256 antes/depois). Esta etapa **não reabre taxonomia nem arquitetura**, não usa Jev,
ensemble, gasto pago, treino preditivo nem push.

## Estado

**Produção executada (2026-11-24/25).** As confirmações do pesquisador para A1 e A2 foram registradas com procedência antes de
qualquer transmissão (`authorisation/phase_authorisation.json`, restrito). Classificação somente Haiku (ferramenta Agent nativa,
`model=haiku`, auto-declarado `claude-haiku-5-5`), assinatura, US$ 0,00 incremental.

| Fase | Status | Validados | Classificados | None válidos | Quarentena | Saídas solicitadas / teto | Retries / teto |
|---|---|---:|---:|---:|---:|---:|---:|
| A1 SLAM es | PARTIAL | 5.096 / 5.098 | 5.041 | 55 | 2 | 5.119 / 5.353 | 21 / 255 |
| A2 STAPLE en | PARTIAL | 4.986 / 5.000 | 4.973 | 13 | 14 | 5.136 / 5.275 | 111 / 250 |
| B | DEFERRED | — | — | — | — | — | — |

PARTIAL = fase inteira processada, unidades em quarentena preservadas (recuperação só com autorização explícita). Lote monitorado
A2: PASS (25/25 pares, 21/25 exatos, Jaccard 0,963, 0 inaplicáveis; revisão cega Sonnet assistida por IA sem defeito).
Interrupções: limite de 5 h da assinatura (HTTP 429; parado e retomado após o reset) e falha TLS do lado do cliente (lotes
mantidos INFLIGHT e redespachados sem consumir tentativa). Detalhes: `execution_notes.md` e o bundle.

## G4 — fechamento da anotação (2026-11-25)

Estado após G4: **A1 COMPLETE 5.098/5.098, A2 COMPLETE 5.000/5.000, 0 quarentenas, B DEFERRED** (completude estrutural;
status científico AI_ASSISTED_ONLY). Módulos: `recovery.py` (tabelas append-only `g4_recovery`, `g4_attempts`,
`record_revisions`, `semantic_alerts` no mesmo SQLite; transição QUARANTINED→VALIDATED atômica e idempotente; teto G4
separado de 36 saídas), `g4_verify.py` (verificação independente stdlib, 51 checagens), `g4_closure.py` (deltas, bundle,
relatório), `g4_reproduce_offline.py`; testes `tests/test_c064_g4.py`.

- 16 quarentenas: 13 recuperadas pela regra determinística `discontinuous-evidence-split-v1` (evidência de construção
  descontínua unida em perguntas com inversão; cada palavra ocorre uma única vez no prompt); 3 por reclassificação Haiku
  dirigida (2 A1 com ID sem prefixo `future_reference`; 1 A2 com passiva na fronteira estativo/eventivo). 4 saídas Haiku
  (3 primárias + 1 retry) sob extensão de autorização registrada; US$ 0,00.
- Alertas semânticos (2 prompts A1 válidos, fora das quarentenas): alert-1 CONFIRMED_ERROR → revisão versionada 1
  (formulaic_expressions removido; present_progressive e formal_informal_address adicionados; original preservado);
  alert-2 CONFIRMED_VALID com ressalva de evidência incompleta. Revisão cega por agente Sonnet separado (assistida por IA).
- Manifesto `data/manifests/c064_g4_annotation_closure_manifest.json`; bundle
  `data/reports/m1_1_c064_G4_ANNOTATION_CLOSURE_BUNDLE.zip`. O manifesto de escala e o bundle de escala anteriores são
  preservados como registro histórico do estado PARTIAL.

## Pós-execução

- `analysis.py` (`python -m buildarticle.data.c064.scale.analysis`): índices restritos `final/restricted/{A1,A2}_prompt_annotation_index.jsonl.gz`
  (com evidência) e `{A1,A2}_item_subject_index.jsonl.gz`; estatísticas sanitizadas em `final/analysis/` (frequências por prompt,
  exercício, evento e aluno, separadas por idioma; densidade; coocorrência; cobertura dos 32 candidatos; subjects não resolvidos).
- `independent_recompute.py` agora também recalcula as estatísticas de anotação lendo o SQLite em modo só-leitura (42/42 batem).
- CLI: `prepare --next --count N [--retry-only]`, `ingest-ready`, `halt <fase> <motivo>`, `resume --clear-capacity-halt`.

## Pacote `src/buildarticle/data/c064/scale/`

| Módulo | Papel |
|---|---|
| `common.py`, `verify.py` | caminhos, valores congelados, verificação da baseline e checksums protegidos (554 arquivos) |
| `protocol.py` | protocolo de produção `c064-source-only-haiku-v2-production-1`: contrato semântico G3.1 (hash próprio) + orçamentos; **novo fingerprint** usado nas chaves de cache |
| `authorisation.py` | gate por corpus (A1/A2 independentes); nunca assume `true`; confirmação exige procedência; fase B sempre recusada |
| `inventory.py`, `batching.py` | inventários A1 (5.098) / A2 (5.000) lidos da G1; 300 reservados excluídos; lotes ≤ 25, determinísticos, homogêneos por idioma |
| `store.py` | ledger (PENDING/INFLIGHT/VALIDATED/QUARANTINED) + cache `source-label-cache-v1` em um único SQLite transacional; claims `BEGIN IMMEDIATE`; orçamento por saída solicitada; halt por validade rolante |
| `runner.py` | supervisor: gate → claim → run dir opaco → ingestão → halt → checkpoint; `resume`; `run_with_classifier` (mocks) |
| `monitoring.py` | amostra A2 de 25 prompts (partição de treino), critérios congelados, avaliação pass 1 × pass 2 |
| `materialize.py` | índices prompt/item, frequências (prompt, exercício, evento, aluno), densidade, coocorrência, 32 candidatos |
| `offline.py`, `cli.py` | preparo offline (congela protocolo/planos/manifesto, semeia ledger) e CLI executável |
| `independent_recompute.py`, `reproduce_offline.py`, `bundle.py` | recomputação independente (stdlib), reprodução a partir do ZIP, montagem/verificação do bundle |

## Fingerprint do protocolo

O fingerprint G3.1 (`742fa575…`) faz hash de todo o documento, inclusive `retry_policy` (4 retries / 44 saídas), prosa de cache e bloco
de status. Como a produção usa outros orçamentos, o fingerprint **difere** (`253a6484…`); o contrato semântico (prompt, schema,
taxonomia, validador+canonicalização por hash de código, batching, template do worker, alias do modelo, contrato de entrada) é
extraído, hasheado à parte e verificado idêntico. O fingerprint G3.1 é preservado como proveniência.

## Orçamentos (saídas solicitadas, contando falhas)

A1 5.098 + até 255 retries = 5.353; A2 5.000 + 25 monitoramento + até 250 retries = 5.275; teto combinado 10.628; retries técnicos 505;
sem transferência entre fases; no máximo 2 tentativas por item e passe; depois, quarentena.

## Retomada e concorrência

Resultado validado e estado do ledger são confirmados na mesma transação. INFLIGHT encontrado após interrupção é **incerto**:
vira tentativa interrompida (contada no orçamento) e o item tenta uma vez mais ou entra em quarentena; nunca é tratado como validado.
Não se afirma semântica exactly-once para a inferência externa.

## Testes

`tests/test_c064_scale.py` — 35 testes com mocks (os 18 casos obrigatórios + fingerprint, instruções idênticas às da G3.1,
identidade de cache, batching, halt rolante, monitoramento, materialização). Nenhuma inferência real.
