# FSE — Status global

> **Nota (2026-12-01):** as tabelas iniciais deste arquivo (gates FSE-0..FSE-4) são históricas e
> não refletem o estado final. O estado final está na seção
> "Execução autônoma FSE-1 → FSE-4 — 2026-12-01 (D-31)", no fim do arquivo.

Atualizado: 2026-11-30 (sessão de execução). Branch de trabalho planejada: `fse-v1` (D-12).
Este arquivo é o registro persistente de retomada. Um item só passa a `PASSED` com evidência
verificada (teste, hash, relatório de revisão independente), nunca por afirmação de subagente.

## Gates

| Gate | Estado | Motivo |
|---|---|---|
| FSE-0.0 Inspeção do repositório | CONCLUÍDA | Três relatórios read-only (simulador/tempo, adaptadores/ledger, estatística/hashes) + verificação direta de N7 |
| FSE-0.1 Implementação das frentes | EM ANDAMENTO | T1 (calendários, agenda, perfil E), T2 (motor com relógio por dia, gerador por subagentes), S (estatística, benchmark), B1 (payload com legenda, cache, pin do P), B2 (autorização, ledger, contexto) |
| FSE-0.2 Configuração experimental | PARCIAL | `configs/fse/design_v1.json` e `providers_v1.json` criados (PROPOSTA, não congelados); E ainda não calibrado |
| FSE-0.3 Preflight de contexto e rotas | PARCIAL | Rota do Haiku: subagentes (D-01). Jev e DeepSeek: capacidade efetiva exige chamada paga (D-09). Verificação pública em curso |
| FSE-0.4 Orçamento e autorização | BLOQUEADO (D-09, D-16) | Sem registro de autorização; teto zero; BLK-1 aberto |
| FSE-0.5 Integração e smoke | PENDENTE | Depende de FSE-0.1 |
| GATE FSE-0 | NÃO PASSADO | Depende de 0.4 e 0.5 |
| FSE-1 Geração (18 trajetórias) | NÃO INICIADA | Depende do GATE; Haiku por subagentes não exige teto financeiro (D-01) |
| FSE-2 Replay | NÃO INICIADA | P e B0–B3 locais; Jev e DeepSeek bloqueados (D-09) |
| FSE-3 Consolidação | NÃO INICIADA | — |
| FSE-4 Auditorias | NÃO INICIADA | — |
| Bundle FINAL | NÃO GERADO | Será gerado com estado real (PARTIAL ou BLOCKED) |

## Verificado até agora

- Hashes (recomputados por leitura de arquivo): LP1 freeze `62ff7dd2…9554`; LP2 freeze V2 `b59e6ff7…4d17`; V2.1 Jev `e6e7997b…9f19`; checkpoint P `9ed355c3…cd19`; bundle LP2 V2 `ce1b7aec…b595`; bundle LP1 `50ea9792…2e`. Fingerprints recomputados: LP1 `70e7c740…8d`, V2 `9f10fbab…c73`, V2.1 `7e7ea153…1f2`.
- Testes-base: `tests/longitudinal` 468 passed, 0 failed (baseline antes de qualquer alteração FSE).
- Contratos FSE: `src/buildarticle/fse/contracts.py`, 16 testes verdes.
- Achados que mudam o desenho (ver `docs/fse/ERRATA_v1.md` e `DECISION_LOG.md`):
  - **N7 (novo):** o payload calendar-v2 do DeepSeek no LP2 não tinha legenda do desfecho (mesmo defeito do Jev V2). Braço LP2 do DeepSeek passa a ser "legenda ausente, efeito desconhecido".
  - **E-01:** a documentação diz meia-vida de 7 dias para P; o modelo congelado usa h = 1 dia (errata, sem edição de arquivo congelado).
  - **Motor:** o motor LP1 usa o índice da lição como tempo, `lesson_id` recusa dia > 50, e o carregador de perfis só aceita A e D. FSE usa caminho próprio, sem editar código congelado, com teste de equivalência no caso diário.
  - **Banco STAPLE:** 4.981 exercícios, 21 subjects, menor pool = 92; agenda de 200 lições: 1.594 distintos em 1.600 sorteios, 0 duplicatas na lição.
  - **Ledger:** o ledger V2 é seguro para processos concorrentes (`BEGIN IMMEDIATE`), mas tem componente DeepSeek mal rotulado como QWEN, custo desconhecido booked como estimado, e reservas mutáveis. O FSE terá ledger próprio.
  - **Autorização:** o gate do LP2 aceita qualquer string não vazia. O FSE exige registro assinado com fingerprint.

## Execução realizada até aqui

- Nenhuma chamada paga. Nenhuma chamada à API Anthropic (instrução do pesquisador, D-01). Nenhuma chamada de rede a provedores de modelo.
- Nenhuma lição FSE gerada. Nenhuma previsão FSE produzida. Nenhum subagente de renderização disparado.
- Relatórios de execução em `docs/fse/execution_reports/`.

## Bloqueios materiais (ver `docs/fse/BLOCKER_REGISTRY.md` quando existir)

1. D-09: autorização financeira e de dados para Jev e DeepSeek (teto, BLK-1, retenção zero verificada).
2. D-08: escolha de réplicas (r = 3 preferido) pendente do pesquisador antes da geração.
3. Espaço em disco de C: (~2,9 GB). Saídas volumosas vão para D:.
4. Identidade do modelo do simulador é auto-declarada (LP-R L4); fica registrada como limitação.

## Retomada — integração offline

- A execução interrompida deixou relatórios das frentes como incrementais; seus estados não foram promovidos a PASSED.
- A suíte inicial identificou 23 falhas no motor: a guarda referenciava `trait_seed`, inexistente em `TrajectorySpec`. A guarda agora deriva a semente `profile_subject_draw` a partir da réplica e perfil, conforme o contrato.
- Após a correção, `pytest tests/fse tests/longitudinal -q --tb=short`: **1164 passed, 2 skipped** (166,10 s). Os skips incluem o diagnóstico offline de E ainda ausente. Testes verdes não substituem integração científica e revisão independente.
- Diagnóstico offline de E iniciado sem chamadas de rede; não declarar conclusão até existir relatório e critérios verificados.
- Branch `fse-v1` criada a partir de `lp-r-remediation`. Revisão de integração identificou bloqueios adicionais em `execution_reports/FSE0_integration_findings.md`.
- Serializador aceita sufixo causal somente mediante opção explícita; mensagens e legenda não alegam mais histórico completo. O guard Jev usa estimativa 0,8 tokens/byte (teto empírico arredondado, não garantia). 89 testes de adaptadores passaram após as mudanças; projeção com corpos reais e calendários T1 está em execução.
- D: medido novamente com aproximadamente 1,60 TB livres; C: aproximadamente 3,08 GB livres.

## Interrupção da retomada

O processo do diagnóstico alternativo foi interrompido antes de produzir seu JSON final; o arquivo gzip em D: é incompleto e não deve ser usado como evidência. A medição de janelas curtas produziu `runs/fse-v1/context/exact_request_bytes_short_v1.json`, ainda não revisada. Dois revisores independentes interromperam por limite de uso; a auditoria final do bundle não ocorreu. O gate FSE-0 permanece NÃO PASSADO e não houve geração de trajetórias nem chamadas pagas.

## Retomada FSE-0 reduzido — estado atual

A revisão prospectiva do Notion e a instrução do pesquisador substituem o desenho anterior: somente A/D, diário/irregular, duas réplicas por célula, horizonte de 100 dias calendários e marcos 50/100. E e os diagnósticos anteriores permanecem como evidência histórica, sem gate vigente. Retenção desabilitada foi confirmada pelo pesquisador; não se afirma verificação independente. O teto aprovado é US$4 global, US$2 por rota, separado de recargas manuais Claude Code limitadas a R$70.

O desenho proposto em `configs/fse/design_100day_v1.json` registra exatamente oito trajetórias, 594 lições e 4.752 outcomes. O diretório `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1` contém oito specs e estados iniciais somente; não contém lições, requests ou respostas FSE-1. A janela comum proposta é 10 dias; estimativa principal US$2,03 e com contingência ilustrativa de 20% US$2,43, antes de ablação, smoke e taxas. A avaliação da conta e da cobrança real ainda não foi feita.

FSE-0 permanece EM REVISÃO, não congelado; nenhum FSE-1 foi executado. O bundle parcial histórico foi preservado. A conclusão depende dos testes, QA, manifesto, commit e confirmação das integrações e limites operacionais.

### Resultado da retomada reduzida

Testes FSE + longitudinal: 1.203 passed, 1 skipped (a coleta ocorreu antes do último módulo HTTP; 18 testes focados posteriores de guard/transporte/replay/ledger/estatística também passaram). Ruff passou no escopo FSE. Revisão independente `reviews/REDUCED_FSE0_QA.md` permanece REVISE. O HTTPS foi testado com mocks, sem envio real; disponibilidade da conta, tokenização, unidade/custo faturável e limites máximos efetivos não foram comprovados. O replay exige limites de cobrança comprovados para não declarar uma estimativa como garantia do teto de US$4. Não existe manifesto prospectivo congelado ou commit de freeze. O diretório compartilhado contém apenas oito `spec.json` e oito estados iniciais: zero requests, lições ou respostas. `HANDOFF_FSE1_BLOCKED.md` não autoriza geração. Gate FSE-0: BLOCKED; FSE-1 a FSE-4: NOT STARTED. O ZIP histórico segue preservado.

## Smoke efetivo e preparação do freeze

Autorização de financiamento Haiku confirmada: recursos próprios na conta Claude Code, R$50 iniciais e complementos manuais até R$70, sem API Anthropic; saldo deverá ser confirmado pelo pesquisador antes de FSE-1 (D-28). Jev e DeepSeek responderam a um request sintético por rota, HTTP 200, com schemas válidos; não foram usados dados de trajetória. DeepSeek: custo reportado US$0,000363384 liquidado. Jev: 8.232 tokens de entrada, 535 de saída; custo não reportado, ledger `UNKNOWN_COST` com US$2 retidos até reconciliação com evidência. O orçamento é o mesmo US$4 global para smoke e operação. A disponibilidade de uma chamada curta não prova capacidade máxima ou orçamento real. Commit de preparação `f79d1b0`; não é freeze. Candidato `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\manifest\FSE0_FREEZE_CANDIDATE_NOT_FROZEN.json`, status DRAFT_NOT_FROZEN. FSE-0 continua BLOCKED até conciliar o custo Jev, comprovar limites de cobrança por request e concluir freeze/revisão; FSE-1 não iniciado.

Reconciliação tarifária autorizada pelo pesquisador: Jev contabilizado como estimativa de US$0,000345744; status UNKNOWN_COST e custo observado nulo, não fatura. DeepSeek informado US$0,000363384. Total contabilizado US$0,000709128. Revisão independente confirmou a integridade do ledger e a preservação dos tokens após correções; 32 testes passaram. O candidato anterior não é freeze e precisa ser regenerado após o commit `1c7b62f` e correções posteriores.

## Atualização de retomada — 1º de dezembro de 2026

O smoke adicional com janela sintética de 10 dias retornou HTTP 200 e schema válido nas duas rotas. Jev reportou 14.284 tokens de entrada e 535 de saída, sem custo informado: a reserva de US$0,003 permanece em risco. DeepSeek reportou US$0,0005139708; o ledger registra US$0,000513971 como risco conservador em `UNKNOWN_COST`, preservando o valor exato no relatório. O total em risco ou liquidado é US$0,004223099. A reconciliação tarifária anteriormente autorizada pelo pesquisador referia-se ao smoke Jev de 8.232 tokens; não se pressupõe autorização para alterar a segunda reserva.

O gate FSE-0 continua BLOCKED: falta demonstrar limites de cobrança por request capazes de sustentar os tetos, concluir revisão e criar manifesto prospectivo, commit e âncora independente. Dois smokes não demonstram limites máximos. O saldo efetivo Claude Code precisa ser confirmado antes de FSE-1. O rascunho `HANDOFF_FSE1_DRAFT.md` não autoriza geração; FSE-1 a FSE-4 permanecem não iniciados. Estas informações atualizam e substituem os trechos anteriores deste status que dizem que nenhuma chamada paga ocorreu ou que a primeira reserva Jev ainda é US$2.

### Confirmação de assinatura Claude

O pesquisador confirmou em 2026-12-01 o uso da assinatura Claude e encerrou a pendência de custo externo da geração (D-29); não é necessária nova confirmação de saldo para essa pendência. Isso não altera os tetos separados de Jev/DeepSeek nem constitui evidência de limites máximos de cobrança dessas rotas. Testes focados de handoff, guard de geração e ledger de replay: 11 passaram. O freeze permanece ausente; o candidato continua `DRAFT_NOT_FROZEN`.

## FSE-0 encerrado para geração — 2026-12-01

Por decisão D-30, FSE-0 está COMPLETE para preparação e geração FSE-1. Freeze `fse-100d-r2-v1-freeze-20261201`, commit `5a10f97b2886ca817d9452ce26e6e26c28aeb35b`, SHA-256 `051ac023d0a8f4bd796ec281567cf1ff682571433d01eb331bec337ba766ff02`. Manifesto em `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\manifest\FSE0_FREEZE.json`. O checkpoint verificou oito specs e estados com 0 de 594 lições comprometidas; FSE-1 ainda não começou. A primeira montagem inválida, com bindings vazios, foi preservada separadamente; foi rejeitada pelo guard e não foi usada para geração. A verificação final é local; as revisões independentes anteriores permanecem limitadas aos escopos reportados, sem alegar nova auditoria independente integral. Os limites máximos de cobrança Jev/DeepSeek foram adiados e o replay pago permanece sujeito a seus controles e tetos existentes.

## Execução autônoma FSE-1 → FSE-4 — 2026-12-01 (D-31)

Esta seção substitui as afirmações anteriores de que FSE-1 a FSE-4 não foram iniciados.

| Etapa | Estado | Evidência |
|---|---|---|
| FSE-0 | COMPLETE | freeze `051ac023…`; adendos de replay V1 `b7385372…` (D-32) e V2 `247fba69…` (D-34) |
| FSE-1 | COMPLETE | 594/594 lições, 4.752 outcomes, 8 trajetórias seladas; 594 subagentes Haiku, todos aceitos na 1ª tentativa; gate independente PASS_WITH_NOTES (`reviews/FSE1_GATE_REVIEW.md`); `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\fse1\reports\FSE1_REPORT.md` |
| FSE-2 | COMPLETE | 594/594 commits com 7 modelos antes da avaliação; 594/594 avaliações; 13 reenvios idênticos (D-37/D-38/D-39); ledger combinado US$1,838 ≤ US$4 (Jev US$1,573 retido como UNKNOWN_COST, estimativa tarifária US$0,32; DeepSeek US$0,254 reportado) |
| FSE-3 | COMPLETE | `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\fse3\` (results.json, 23 tabelas, 12 figuras); reprodução clean-room 2.927/2.927 |
| FSE-4 | COMPLETE | auditorias A PASS, B PASS, C PASS, D SOUND_WITH_CAVEATS; E sobre o bundle final |
| Bundle final | COMPLETE_WITH_NOTES (Auditoria E V3) | `D:\BuildArticle_FSE\fse-100d-r2-v1-final-v3\FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip`, SHA-256 `4b6475df8b6af19d2f10875867773d3d6d129121ff5da06eedc9243513b193a1`, 7.673 membros, 27.165.196 bytes; v1 (`-final`) e v2 (`-final-v2`) preservados com seus relatórios de auditoria E (INCOMPLETE, corrigidos). Notas cosméticas abertas: referência "§10" na linha 14 do relatório (deveria ser §11); contagem de asserções da checagem 5 inclui 1.180 NOT_ASSESSABLE |

Resultado principal (dia 100, concordância tie-aware macro): P 0,5614; B2 0,5568; B3 0,5534; DeepSeek 0,5404; Jev 0,5165; B0/B1 0,5. Relatório completo: `docs/fse/final/FINAL_SCIENTIFIC_REPORT.md`. Technical execution: COMPLETE. Scientific integrity: PASS.
