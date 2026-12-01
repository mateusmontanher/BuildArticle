# FSE — Registro de tarefas, DAG e propriedade de arquivos

Atualizado: 2026-11-30. Estados: `PENDING | READY | RUNNING | REVIEW | PASSED | FAILED | BLOCKED`.

## DAG (dependências)

```
FSE0-INS (inspeção, 3 agentes read-only) ──► FSE0-CON (contratos, integrador) ──┬─► FSE0-T* (agente T: tempo, E, agenda, simulador)
                                                                               ├─► FSE0-B* (agente B: adaptadores, contexto, ledger)
                                                                               └─► FSE0-S* (agente S: estatística, marcos, benchmarks, Pareto)
FSE0-T*, FSE0-B*, FSE0-S* ──► FSE0-INT (integração + testes de regressão, integrador) ──► FSE0-QA (agente D, independente)
FSE0-QA ──► FSE0-FREEZE (manifesto, hashes, commit) ──► FSE0-GATE ──► FSE1 (geração por subagentes) ──► FSE2 (replay)
FSE2-LOCAL (P e B0–B3) ─────────────────────────────────────────────┘        FSE2-PAGO (Jev, DeepSeek) ── BLOQUEADO (D-09)
FSE3 (consolidação) ──► FSE4 (auditorias independentes) ──► BUNDLE ──► AUDITORIA DO BUNDLE (agente D2)
```

## Tarefas

| ID | Objetivo | Responsável | Depende de | Arquivos de propriedade (escrita) | Saída esperada | Critério de aceitação | Estado |
|---|---|---|---|---|---|---|---|
| FSE0-INS-1 | Inspeção do simulador, tempo, engine, agenda, STAPLE | Agente de inspeção 1 | — | nenhum (read-only) | Relatório ExecutionReport | Achados com file:line | RUNNING |
| FSE0-INS-2 | Inspeção de adaptadores, serialização, ledger, contexto | Agente de inspeção 2 | — | nenhum (read-only) | Relatório | Achados com file:line | RUNNING |
| FSE0-INS-3 | Hashes LP1/LP2/V2.1/P, parâmetros de freeze, testes-base | Agente de inspeção 3 | — | nenhum (read-only) | Relatório com hashes | Hashes recomputados | RUNNING |
| FSE0-CON | Contratos compartilhados (IDs, sementes, calendário, marcos, legenda) | Integrador | INS-1..3 | `src/buildarticle/fse/contracts.py`, `src/buildarticle/fse/__init__.py`, `tests/fse/test_fse_contracts.py` | Módulo + 15 testes | `pytest tests/fse` verde | PASSED |
| FSE0-T1 | Caminho de engine com calendário irregular (dia decorrido), sem alterar LP1 | Agente T | CON | `src/buildarticle/fse/temporal/`, `tests/fse/temporal/` | Gerador de calendário, timestamps, store/history por dia | Testes: sem eventos em pausas; tempo = dia decorrido; LP1 intacto (hash) | PENDING |
| FSE0-T2 | Perfil E: fórmula, parâmetros, calibração offline, critérios | Agente T | CON | `configs/fse/profiles_fse_v1.json`, `src/buildarticle/fse/simulator/`, `tests/fse/simulator/` | Config E + relatório de diagnóstico offline (renderização perfeita, sem preditor) | Critérios de D-04 verificados | PENDING |
| FSE0-T3 | Agenda pareada exógena, 200 lições, estoque STAPLE | Agente T | CON | `src/buildarticle/fse/agenda/`, `tests/fse/agenda/`, `configs/fse/design_v1.json` (somente leitura pelo T) | Agendas e calendários por réplica + verificação de estoque | Sem duplicidade intra-lição; repetições reportadas | PENDING |
| FSE0-T4 | Driver de geração por subagentes (requisição, validação, tentativa, selagem) | Agente T | T1..T3 | `src/buildarticle/fse/generation/`, `scripts/fse_gen_step.py`, `tests/fse/generation/` | Driver idempotente com ledger de tentativas | Teste de retomada e de rejeição de resposta inválida | PENDING |
| FSE0-B1 | Regressão semântica do Jev (legenda y=0 CORRECT, y=1 INCORRECT) no payload final | Agente B | CON | `src/buildarticle/fse/adapters/`, `tests/fse/adapters/` | Testes com inversão controlada e permutação | Payload real inspecionado; regressão falha se a legenda inverter | PENDING |
| FSE0-B2 | Medição e projeção de contexto em 50/100/150/200 lições (bytes e tokens) | Agente B | CON, T3 | `src/buildarticle/fse/context/`, `tests/fse/context/`, `configs/fse/context_policy_v1.json` | Tabela de contexto por marco e por rota | Fixtures representativas; limite por rota verificado na documentação pública | PENDING |
| FSE0-B3 | Política causal comum de janela e compactação determinística | Agente B | B2 | `src/buildarticle/fse/context/` | Função de compactação com equivalência semântica testada | Sem LLM sumarizadora; sem estatísticas fora da janela | PENDING |
| FSE0-B4 | Ledger orçamentário com reservas atômicas, teto zero e recusa de chamadas pagas | Agente B | CON | `src/buildarticle/fse/ledger/`, `tests/fse/ledger/`, `configs/fse/budget_policy_v1.json` | Ledger SQLite com BEGIN IMMEDIATE, custo desconhecido = null | Teste de concorrência (threads) e recusa sem autorização | PENDING |
| FSE0-S1 | Métricas e marcos em dois eixos, blocos, C4-V2 do FSE, diferenças pareadas com bootstrap por célula | Agente S | CON | `src/buildarticle/fse/stats/`, `tests/fse/stats/` | Pipeline com fixtures sintéticas e implementação de referência independente | Recalcula métricas do LP2 e confere; IC por trajetória | PENDING |
| FSE0-S2 | Benchmark de P e baselines por lote (CPU e parede, repetido) | Agente S | CON | `src/buildarticle/fse/benchmark/`, `tests/fse/benchmark/`, `runs/fse-v1/benchmark/` | JSON de benchmark com resolução do relógio e custo estimado | Nada de custo observado; resolução declarada | PENDING |
| FSE0-S3 | Pareto (desempenho × custo, desempenho × latência, LL/Brier × custo) e tabelas econômicas | Agente S | S1, S2 | `src/buildarticle/fse/stats/pareto.py`, `tests/fse/stats/` | Fronteiras com dominância estrita | Dominância testada com casos sintéticos | PENDING |
| FSE0-INT | Integração, testes de regressão e de LP1/LP2 intactos | Integrador | T*, B*, S* | `docs/fse/**` (integrador), `tests/fse/test_integration.py` | Relatório de integração | `pytest tests/fse tests/longitudinal` verde; hashes LP1/LP2 inalterados | PENDING |
| FSE0-QA | Revisão independente (código, testes, causalidade, legenda, calendários, contexto, custos) | Agente D | INT | `docs/fse/reviews/` | ReviewReport | Nenhuma CRITICAL aberta | PENDING |
| FSE0-FREEZE | Manifesto de freeze, hashes de código, configs, agendas e calendários; commit | Integrador | QA | `data/manifests/fse_freeze_v1.json` | Manifesto e commit | Hashes verificados por script | PENDING |
| FSE0-GATE | Avaliação do gate FSE-0 | Orquestrador | FREEZE | `docs/fse/STATUS.md` | Decisão de gate | Critérios da spec §7 | PENDING |
| FSE1 | Geração das 18 trajetórias (subagentes Haiku, D-01) | Agente T + orquestrador | GATE | `runs/fse-v1/trajectories/` | Trajetórias seladas | Sequência causal; sem eventos artificiais | BLOCKED (aguarda GATE) |
| FSE2-LOCAL | P e B0–B3 sobre as trajetórias (sem custo) | Agente S | FSE1 | `runs/fse-v1/predictions/` | Previsões com commit antes da avaliação | Cobertura e informação admissível | BLOCKED |
| FSE2-PAGO | Jev e DeepSeek sobre as trajetórias | Agente B | FSE1 + autorização | — | — | Autorização explícita (D-09) | BLOCKED (D-09) |
| FSE3 | Consolidação científica | Agentes S + integrador | FSE2 | `docs/fse/`, `runs/fse-v1/analysis/` | Métricas, figuras, Pareto | — | BLOCKED |
| FSE4 | Auditorias independentes A–D | Agente D | FSE3 | `docs/fse/reviews/` | ReviewReports | — | BLOCKED |
| BUNDLE | `FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip` | Integrador | FSE4 ou estado PARTIAL | `scripts/fse_bundle.py`, `docs/fse/` | ZIP + SHA256SUMS + SHA-256 do ZIP | Verificação de hashes | PENDING |
| BUNDLE-AUD | Auditoria de completude e autossuficiência do bundle | Agente D2 | BUNDLE | `docs/fse/reviews/` | ReviewReport | — | PENDING |

## Concorrência e limites

- Frentes T, B e S rodam em paralelo com propriedade de arquivos disjunta (coluna "Arquivos de propriedade").
- Worktrees não são usados: a LP-R registrou que o disco não comporta worktrees, e C: tem ~2,9 GB livres.
- Único integrador para merges, para `docs/fse/**` e para `data/manifests/fse_*`.
- Processos pagos: proibidos até a autorização (D-09). Geração por subagentes: concorrência de 18 por rodada.

## Revisão vigente — 100 dias

A tabela anterior é histórica. Desenho ativo: A1/A2/D1/D2, réplicas 1–2, horizonte 100 dias, marcos 50/100; E e D-22 excluídos do gate. `configs/fse/design_100day_v1.json` é PROPOSED_NOT_FROZEN. Atividades: configuração e contagens REVIEW; contexto/orçamento REVIEW (10 dias, US$4 global autorizado); driver/ledger/replay REVIEW com testes locais; verificação efetiva das rotas e limites BLOCKED/PENDING; revisão independente em andamento; manifesto, commit de freeze e handoff executável PENDING. FSE-1–FSE-4 NOT STARTED por instrução explícita do pesquisador.

## Estado final — 2026-12-01 (D-31)

FSE0-* PASSED (freeze 051ac023…). FSE1 PASSED (594/594, gate PASS_WITH_NOTES). FSE2 PASSED (594/594 commits e avaliações; reenvios D-38/D-39). FSE3 PASSED (results.json; clean-room 2.927/2.927). FSE4 auditorias A/B/C PASSED, D SOUND_WITH_CAVEATS. BUNDLE: construído em `D:\BuildArticle_FSE\fse-100d-r2-v1-final\`; BUNDLE-AUD: auditoria E sobre o ZIP final. Ablação: retirada (D-33). Nenhuma tarefa BLOCKED.
