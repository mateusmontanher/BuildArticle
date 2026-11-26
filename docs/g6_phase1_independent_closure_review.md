# G6 Phase I — revisão independente de encerramento

Revisão independente da execução anterior (commits `a60f722`, `090d459`, `930fdfa`), feita em
2026-11-26 a partir do Notion §21.1–21.4A, §21.10 (itens aplicáveis à Fase I) e §22, dos
documentos `docs/g6_phase1_*` e do código/testes G6. Não foi encontrada no repositório uma
especificação de implementação da Fase I separada; a matriz abaixo usa o Notion como fonte
canônica. Nenhum outcome de validação/teste, Population B, chamada externa, treino, G6.3 ou
alteração de anotações, taxonomia ou partições. Gasto incremental: US$ 0.

## 1. Avaliação da execução anterior

Os números centrais foram confirmados sem divergência: 535.638 eventos, 1.815 alunos,
1.699.654 tokens, 12.904 grafos em quarentena, 29.513 padrões, 22.079 padrões com erro,
112.901 reutilizações potenciais, métricas S0/S1 e o bundle V2 (SHA-256 `de9b4ed9…`, 65
arquivos sem deriva em relação à árvore de trabalho). O inventário refatorado reproduziu
byte a byte o JSON provisório anterior. O veredito PARTIAL era justificado, mas apoiado em
afirmação genérica ("cobertura incompleta"). As lacunas reais eram específicas e locais:

| ID | Deficiência | Tipo |
| --- | --- | --- |
| D1 | Sem cenários de volume **com roteamento** (G6.1 pede "com e sem roteamento"); só R0/R1. | implementação |
| D2 | Plano de amostragem só como função pura; nenhuma população de padrões, estratos probabilísticos/dirigidos derivados dos dados nem fingerprint da população. | implementação |
| D3 | Extração de vizinhanças executada apenas implicitamente dentro do inventário; nenhuma evidência agregada sobre dados reais. | verificação/documentação |
| D4 | Não havia ligação `AttributionResult` → agregação evento-subject; flags de evento (fora da taxonomia, não atribuível, evidência insuficiente, defeito de anotação), proveniência de modelo e versão de protocolo não eram preservados no registro bruto agregado. | implementação |
| D5 | Sem função de comparação agregada das políticas (taxa, cobertura, censura por subject/estrato/aluno); exemplo 60/25/15 da especificação não testado. | implementação |
| D6 | Estratos de evento (formato, densidade, aluno, nº de erros, partição, grafo, elegibilidade preliminar, incidência por subject) sem recomputação independente. | verificação |
| D7 | S0/S1: só micro Brier/log loss/cold start e bootstrap reproduzidos; macro, cobertura n≥k, quantis e faixas de suporte, chaves armazenadas e frações pareadas não reproduzidos. | verificação |
| D8 | Inventário/auditorias não vinculavam a leitura ao fingerprint lógico da projeção (só a comparação S0/S1 o fazia). | reprodutibilidade |
| D9 | Script do bundle fixo no nome V1 com proibição de sobrescrita, de modo que V2 não era reproduzível pelo script versionado; V2 omitia `g6_phase1_closure_reconciliation.md`. | reprodutibilidade/documentação |
| D10 | `m1_1_c064_g6_token_audit_checkpoint.md` mantinha "1.594 eventos com autoapontamento e ciclo", número exclusivo apresentado como total (correto: 1.699 sobrepostos; 1.594 exclusivos). | documentação |

## 2. Correções e verificação

* D1/D2 — `g6/population.py` + `scripts/g6_phase1_closure_reports.py` →
  `data/reports/c064_g6_pilot_population_aggregate.json`. População: 22.079 padrões de erro
  utilizáveis (134.980 eventos), 18 estratos probabilísticos mutuamente exclusivos (formato ×
  densidade de labels 0/1/2+ × tokens incorretos 1/2/3+), 9 estratos dirigidos sobrepostos
  (single_label 1.386, multilabel 20.362, no_labels 331, multiple_errors 10.851,
  dependency_interaction 7.042, rare_subject 1.143, high_multiplicity 2.383, singleton 11.222,
  only_non_candidates 4 padrões) e 3 estratos declarados **não deriváveis localmente**
  (fenômeno interlínguas, ambiguidade lexical/ortográfica, evidência insuficiente). Limiares
  de raridade (quartil inferior de incidência; 10 subjects) e alta multiplicidade (p90 = 11)
  são `PROPOSED_NOT_APPROVED`. Fingerprint da população
  `1842ab89522560b40700e41cc943f80a0d887ae5b320c1a7ca211a42c66f14b1`; nenhuma amostra,
  semente, fração ou tamanho foi escolhido. Roteamento (chamadas / eventos cobertos):
  R0 sem cache 134.980; R1 cache exato 22.079 / 134.980; R2 só padrões com labels 21.748 /
  128.219 (331 sem label → abstenção/diagnóstico); R3 só com candidato preliminar 21.744 /
  128.212 (**apenas sensibilidade, não recomendado**: filtrar por elegibilidade antes da
  atribuição pode redirecionar erros). Eventos corretos utilizáveis: 387.754 em 7.434 padrões,
  que ainda exigem regra validada de avaliabilidade antes de CORRECT_SUPPORTED. 3.918 eventos
  com erro em quarentena ficam fora. Distribuição de eventos com erro por aluno: mediana 61,
  p90 142, máx. 602 (sem IDs).
* D3 — `data/reports/c064_g6_evidence_extraction_aggregate.json`: 179.739 vizinhanças (=
  tokens incorretos em grafos válidos), 65.909 tokens incorretos na raiz, 32.214 com governador
  também incorreto, 89.441 com dependentes, 25.573 com dependente incorreto, 27.577 com irmão
  incorreto; 22.795 eventos com interação de dependência entre erros; zero POS, relação ou
  morfologia ausentes. Vizinhança é contexto sintático da referência pós-resposta; não
  propaga erro nem estabelece causa.
* D4 — `aggregation.EventAttribution`, `occurrences_from_result`, `attribute_event`: valida o
  resultado contra o pedido, usa L_e completo antes de qualquer elegibilidade, preserva flags,
  proveniência e versão; falha técnica lança erro e nunca vira observação. Um resultado em
  cache por padrão gera registros por evento sem fundir eventos.
* D5 — `g6/policy_comparison.py`: projeta os mesmos estados brutos sob as cinco políticas e
  agrega taxa de erro, cobertura, estados censurados, por subject, por estrato e quantis de
  cobertura por agrupamento (aluno) sem IDs. Teste reproduz 25% / 29,41% / 40%.
* D6/D7 — `scripts/g6_independent_closure_check.py` (21/21 PASS) e
  `scripts/g6_independent_replay_full_check.py` (19/19 PASS), sem importar inventário,
  população, evidência, grafo, ranking ou comparação; ambos conferem o fingerprint da
  projeção. Resultados em `data/processed/m1_1_c064_g6/sanitized/independent_*_check.json`.
* D8 — `store.VerifiedRows` recomputa o fingerprint `6ed4f9b2…` durante a leitura e descarta
  resultados em divergência; usado pelo inventário e pela população.
* D9 — o script do bundle aceita destino e gera V3 (`…_BUNDLE_V3.zip`); V1/V2 preservados.
* D10 — documento corrigido com nota.

## 3. Matriz de reconciliação do Definition of Done

Estados: PASS, PARTIAL, FAIL, DEFERRED (legitimamente fora da Fase I). "Antes" indica o estado
da execução anterior quando diferente.

| ID | Requisito (Notion) | Evidência de implementação | Verificação independente | Estado | Ação restante | Fase |
| --- | --- | --- | --- | --- | --- | --- |
| B1 | Revalidar inventário/fingerprints pós-remediação (§21.1) | `m1_1_c064_g6_baseline_checkpoint.md` | verificador de partição 14/14; fingerprints G5.2-R | PASS | — | I |
| B2 | Outcomes só de treino autorizado; sem validação/teste/Population B (§21.1) | `g6/reader.py`, `g6/source.py`, `g6/store.py` | testes sentinela (`test_c064_g6_reader/store`); membership 535.638/1.815 | PASS | — | I |
| B3 | Controle de acesso a dados protegidos | `outcome_guard` (registro, hook, leitores G6), projeção ignorada pelo Git | testes do guard; incidente de leitura fora do guard documentado | PASS (guard de aplicação, não isolamento de SO) | — | I |
| A1 | Dicionário de dados (§21.2) | `g6_phase1_data_contract.md` | — | PASS | — | I |
| A2 | Mapa de linhagem | idem | — | PASS | — | I |
| A3 | Preservação de token_id, forma, POS, morfologia, relação, head, label | `source.py`; auditoria de tokens | reconciliação com a fonte: 0 divergências; 0 campos ausentes (D3) | PASS | — | I |
| A4 | Formato, idioma prompt/referência, cobertura, ausentes | `g6_phase1_slam_source_contract.md`, estratos | recomputação independente dos estratos (D6) | PASS | — | I |
| A5 | Índices de head, raiz, ciclos, erros de parser | `graph_audit.py`, `g6_phase1_dependency_validation.md` | `g6_graph_source_reconcile.py`; validador próprio no check de padrões/encerramento | PASS (12.904 em quarentena, sem reparo) | — | I |
| A6 | Prompt apresentado vs referência; diagnóstico de alinhamento | `g6_alignment_audit.py`, `c064_g6_alignment_aggregate.json` | — | PASS como diagnóstico; alinhamento verificável inexistente → abstenção | — | I (limitação) |
| A7 | Variação da referência e seleção condicionada à resposta | 769/5.098 prompts com várias referências | — | PASS | — | I |
| A8 | Relatório de bloqueios | `g6_phase1_g63_readiness.md`, este documento | — | PASS | — | I |
| I1 | Contagens: corretos, com erro, sem tags, single, multilabel (§21.3) | `c064_g6_event_strata_aggregate.json` | D6: 21/21 | PASS (antes: sem verificação) | — | I |
| I2 | Estratificar por formato, subject, aluno, nº de erros, alinhamento | idem + quantis por aluno | D6 | PASS (antes PARTIAL) | — | I |
| I3 | Identidade de padrão sobre a entrada efetiva, sem dados de aluno; colisão | `patterns.py`, `inventory.py` | `g6_independent_pattern_check.py` (digest `daf80f01…`) | PASS | fingerprint de modelo só existe após escolha de modelo | I / II |
| I4 | Separar padrões, multiplicidade e distribuição por aluno | inventário + população | D6 (quantis) | PASS | — | I |
| I5 | Cache e volume com e sem roteamento | `routing_scenarios` (D1) | D6 (routing) | PASS (antes PARTIAL) | custo monetário requer tokens/preço do piloto | I / II (G6.5) |
| I6 | Fingerprint do agrupamento | `daf80f01…` | reproduzido | PASS | — | I |
| I7 | Plano de amostragem | `pilot.py`, `population.py`, `g6_phase1_pilot_sampling.md` | D6 (estratos, limiares, fingerprint) | PASS (antes PARTIAL) | congelar semente/fração/tamanhos | II (G6.3) |
| S1 | Contagens C/F por aluno-chave, normalização e POS ausente fixados (§21.4A) | `ranking.py` | testes de normalização | PASS | — | I |
| S2 | Atualização atômica causal, empates | `ranking.py`, `comparison.py` | testes de atomicidade; replay independente | PASS | — | I |
| S3 | Suporte, quantis, cobertura n≥k, cold start, Brier, log loss micro/macro, por suporte | `c064_g6_comparison_complete_diagnostics.json` | micro + bootstrap (antes); D7: 19/19 | PASS (antes PARTIAL) | — | I |
| S4 | Prior idêntico; separar dev/auditoria se houver ajuste | prior Beta(1,1) fixo | — | PASS (sem ajuste; separação N/A) | — | I |
| S5 | Decisão S0/S1 | `g6_phase1_s0_decision.md` | — | PASS (S0 aprovado; S1 controle) | — | I |
| S6 | Ranking nunca alimentado por labels imputados nem enviado ao classificador | `evidence.HistoricalProbability`, `Reconciler` local | testes | PASS | — | I |
| C1 | E_e e vizinhança determinística testada (§21.4) | `evidence.extract` | testes sintéticos; D3 em dados reais + recomputação independente | PASS (antes PARTIAL na evidência) | — | I |
| C2 | Não propagar erro pela árvore | `extract` não transfere estado | teste | PASS | — | I |
| C3 | A_e ⊆ L_e; sinalizar defeito de anotação; candidatos completos antes da elegibilidade | `validate_result`, `attribute_event` | testes | PASS | — | I |
| C4 | Zero/um/vários subjects; direta, relacional, concorrentes, fora da taxonomia, não atribuível, falha técnica | `AttributionResult` | testes | PASS | — | I |
| C5 | Registro bruto (evento, subject) com estado, posições, evidência, justificativa, proveniência, versão, flag fora da taxonomia | `EventAttribution` (D4) | testes | PASS (antes PARTIAL) | — | I |
| C6 | CORRECT_SUPPORTED exige avaliabilidade e evidência | `aggregate`, `validate_result` | testes | PASS | regra de avaliabilidade C_e real | II (G6.3/G6.4) |
| C7 | Agregação por evento-subject, uma linha, conflitos preservados | `aggregate`, `project_event` | testes | PASS | — | I |
| C8 | O_FULL, O_EVAL, ABSTAIN, PESSIMISTIC, ABSTAIN_PARTIAL; falha técnica nunca convertida | `policies.py` | tabela completa estado × política | PASS | — | I |
| C9 | Comparar políticas sem novas chamadas; cobertura/censura por subject, aluno, formato, densidade; exemplo 60/25/15 | `policy_comparison.py` (D5) | teste do exemplo | PASS (antes PARTIAL) | execução sobre atribuições reais | II (G6.4) |
| C10 | Interface de reconciliação estatística separada; fórmula não congelada | `ReconciliationEvidence` | testes | PASS | escolha da regra | II (G6.4) |
| P1 | Requisitos de autorização para G6.3 | `g6_phase1_g63_readiness.md` | — | PASS | decisão do pesquisador | II |
| P2 | Critérios de aceite propostos | idem (categorias) | — | PASS como proposta | limiares numéricos | II |
| P3 | Infraestrutura de amostragem dev/auditoria, probabilística + dirigida | `pilot.sample`, `population` | testes + D6 | PASS | — | I |
| P4 | Tamanho do piloto, orçamento, provedor, política definitiva | — | — | DEFERRED | gates do pesquisador | II |
| Q1 | pytest, Ruff, mypy strict, uv lock | ver checkpoint final | — | PASS | — | I |
| Q2 | Recomputação independente read-only | 6 scripts independentes | — | PASS | — | I |
| Q3 | Bundle sanitizado + varredura | V3 | scan de 535.638 eventos | PASS (scan exato limitado) | — | I |
| Q4 | Reprodutibilidade vinculada a fingerprints | D8, D9 | — | PASS | — | I |
| Q5 | Documentação com resultados reais, status por subfase, commit local sem push | este documento, checkpoint | — | PASS | — | I |

## 4. Estado final

**G6 Phase I (G6.0, G6.1, G6.1-S e fundação G6.2): COMPLETE.** Todos os requisitos da Fase I
estão PASS; os itens DEFERRED (P4 e as ações marcadas "II") dependem de autorização ou de
atribuições ainda inexistentes e não são bloqueios da Fase I. G6.3 permanece NÃO AUTORIZADA;
nenhuma política, regra token→subject ou imputação foi aprovada.

## 5. Limitações científicas mantidas

A resposta efetiva do aluno não está disponível; a referência é escolhida após a resposta e é
evidência pós-resposta. Não há alinhamento verificado espanhol→inglês; presença no enunciado
não prova avaliabilidade na referência. Grafos em quarentena não foram reparados. Identidade
de padrão é igualdade exata do payload provisório, não equivalência linguística. Os estratos
dirigidos de tradução, ambiguidade lexical/ortográfica e evidência insuficiente não são
deriváveis sem evidência adicional. O guard é de aplicação, não isolamento de SO; a varredura do
bundle é por valores exatos e não prova ausência de toda divulgação indireta. O replay S0/S1
mede previsão histórica de labels de token condicionados à referência, não validação de
atribuição por subject.
