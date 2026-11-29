# V0 · Preparação da população de validação e snapshots prequenciais

**Versão `v0-validation-snapshots-v1`**, contrato de snapshot `v0-snapshot-contract-v1`, índice de avaliação `v0-evaluation-index-v1`. O contrato de features é `c1-p-contract-v1` (ADR-0023), com o motor C2 (ADR-0024). As decisões V0 estão no [ADR-0025](adr/ADR-0025-v0-validation-snapshots-and-horizon-order.md) e no [registro de decisões](../data/manifests/v0_decision_register_v1.json). Resultados, reconciliação e QA estão no [relatório de fechamento](v0_closure_ptbr.md).

## 1. Escopo e limites

A V0 prepara os 519 estudantes de PROJECT_VALIDATION (Policy B, `split-v1`, semente 20261119) para o treino e a avaliação científica de P. Ela entrega três produtos, ligados por uma única identidade de snapshot:

1. **Entrada (janela azul):** o vetor pré-resposta `X = [alpha, e_star, v, t]` de cada exposição P30 posicionada. É reconstruído só com o prefixo causal admissível.
2. **Avaliação (janela verde):** o alvo binário da tentativa-âncora (H = 1), as referências aos outcomes admissíveis posteriores do mesmo estudante × subject e o status de cada horizonte H = 1..10.
3. **Histórico observável:** o ledger e os históricos estudante × subject, que comparadores futuros (Transformer, LLM) podem reconstruir com seu próprio formato.

O que a V0 não faz:

- não treina, calibra nem escala P;
- não calcula métricas preditivas nem cria `p` fictícios;
- não ajusta prior, imputações, taxonomia, máscara P30 nem regras de rotulação com dados de validação;
- não acessa PROJECT_TEST;
- não promove artefatos de validação para caches ou datasets de treino;
- não altera artefatos G1–G7, C1 ou C2.

## 2. Arquitetura: um pipeline, três stores

```text
PROJECT_VALIDATION (519 estudantes)
  V0.1  provedor (só tentativas autorizadas) → ledger + observações evento × subject
        A1 source-only (cache) · padrão G6 exato (cache G6.6 ou atribuição V0 D1) · máscara P30 · NP5
  V0.2  por estudante, UMA reprodução no motor C2 (emit_all=True), lote causal = dias exatos
        → snapshot pré-lote de toda exposição P30 posicionada → features factuais e numéricas
  V0.3  com os MESMOS snapshots e identidades → alvo H=1 + membros da janela verde + status H=1..10
        (regra primária D2 e regra conservadora de sensibilidade)
  V0.4  QA independente, fingerprints lógicos, reprodução
```

| Store (restrito, fora do Git) | Conteúdo | Consumidor |
| --- | --- | --- |
| `observations.sqlite3` | `event_ledger`, `subject_history` (+ views `exposure_history`, `supervised_history`), `pair_manifest`, `annotations` (revisões A1, sem texto), `session_order_audit`, `pending_*` | Processamento histórico autorizado; `ObservableHistory` só para prefixos |
| `inputs.sqlite3` | `input_snapshots` (factual + contadores), `numeric_snapshots` (X na ordem C1 + flags de imputação), `parameters` (congelados do treino) | **Único** store visível ao adaptador de predição (`PredictionInputs`) |
| `evaluation.sqlite3` | `anchor_targets` (alvo H=1, proveniência), `window_members` e `horizon_status` (por regra) | Só o harness de avaliação (`ValidationEvaluation`) |

Caminho: `data/processed/m2_validation/restricted/v1/`. A publicação é atômica: os três arquivos são construídos em staging e ligados juntos. Uma revisão existente nunca é sobrescrita; reconstruí-la é uma verificação de reprodução por fingerprint lógico.

## 3. V0.1 · Observações de validação (contratos congelados reaplicados)

- **Acesso** ([`access.py`](../src/buildarticle/data/v0/access.py)) é fail-closed. A ordem é:
  1. manifesto de autorização V0;
  2. SHA-256 físico de 17 entradas fixadas (split, protocolo Policy B, máscaras G7, C1, manifesto C2, store G6.7, cache A1, índice G1 de validação, arquivos do provedor);
  3. contrato C1 e política P30;
  4. parâmetros C2;
  5. população: 519 estudantes e 147.804 tentativas, reconciliadas com os agregados G1.

  Os blocos do provedor são selecionados por `event_id` e estudante **antes** de qualquer rótulo ser interpretado. Bytes de treino e de teste atravessam o fluxo, mas nunca são decodificados. O índice G1 de teste nunca é aberto.
- **Identidades:** `event_id` (tentativa), `exercise_id` (item canônico G1), `student_id` (referência Policy B), sessão e índice nativos (metadados), `replay_order` = posto de `original_event_order` (protocolo Policy B).
- **Subjects candidatos:** registro A1 VALIDATED do prompt. Vem do cache de treino ou, para os prompts só de validação, do store V0 (D1). Ambos usam a mesma identidade de cache `source-label-cache-v1`.
- **Quarentena estrutural:** é o mesmo critério G6 (`graph_status`, prompt ausente). O padrão G6 exato vem de `g6.inventory._pattern`.
- **Rotas e outcomes:** a rota sai de `g6.optimistic.route_event`.
  - **Totalmente correto:** y = 0 otimista determinístico via `g67.subject_rows`. Não há chamada externa. Quando o padrão existe no cache, a igualdade com G6.7 é verificada.
  - **Com erro:** atribuição ABSTAIN de um payload **idêntico**, incluindo a máscara de erro da própria tentativa. Ela vem do cache G6.6 ou da execução V0 (D1) e é projetada pela mesma `g67.subject_rows`.
  - **Regra de reuso:** o y nunca é reutilizado só pela identidade do exercício.
- **NP5** fica excluído dos outcomes primários. A máscara P30 é `c064_g7_mask_train_primary_v1` (22 subjects).
- **Durações:** nulos originais preservados. Negativos recebem a constante C1.1 de treino 14.340.321/522.827 s ≈ 27,4284 s (a validação não tem nenhum).
- **Predicado de exposição** (C1-B / ADR-0024): uma observação G6 com subject em P30 e tentativa posicionada.

## 4. V0.2 · Reconstrução causal (motor C2 reutilizado)

[`snapshots.py`](../src/buildarticle/data/v0/snapshots.py) chama `buildarticle.data.c2.engine.replay_student(..., emit_all=True)`. Esse é o mesmo motor C2, e a única mudança é um argumento opcional. Com o padrão `False`, a saída é idêntica à do commit `ed5a718` para as 1.291.189 linhas de treino ([prova](../data/reports/v0_engine_equivalence.json)).

- **Lote causal:** estudante × valor exato de `days`, posto calculado sobre o ledger completo. O processamento de cada lote segue quatro passos:
  1. congelar os estados;
  2. emitir os snapshots de todas as exposições do lote;
  3. incorporar atomicamente as exposições (E\*), as durações (T) e os outcomes (alpha, V);
  4. passar ao próximo lote.
- **Snapshot para toda exposição P30 posicionada** (não só para as supervisionadas). Assim o conjunto de entradas de predição não depende da disponibilidade do y. A elegibilidade H=1 fica no store de avaliação.
- **Fórmulas:** idênticas à C2 (§6 de `c2_feature_engineering_ptbr.md`), com os parâmetros congelados do treino:

| Parâmetro | Valor (precisão integral) | Origem |
| --- | --- | --- |
| π_train | 110.244/1.291.189 = 0,08538176827714611 | C2, prior global (sem LOSO na validação) |
| m, h | 5, 7 dias | configuração C1/C2 |
| fill de T indisponível | 13,706002400960383 s (mediana de treino) | ADR-0024 C |
| fill de V indisponível | 0,14190901230831393 (média de treino) | ADR-0024 C |
| duração negativa | 14.340.321/522.827 s | C1.1 |

- **Estatísticas suficientes guardadas:** `n_outcomes`, `n_errors`, `n_exposures`, `last_exposure_days`, `delta_days`, `n_outcome_groups`, `n_valid_transitions`, `n_alternations`, `n_tie_excluded_boundaries`, `n_internal_tied_outcomes`, `n_response_times`, `sum_response_times` (float e fração exata), `n_imputed_response_times` e os status de disponibilidade. Com elas, `PredictionInputs.numeric_matrix(m, h)` reconstrói alpha e E\* para m ∈ {2, 5, 10} e h ∈ {1, 7, 30} sem reprocessar nada.

## 5. V0.3 · Índice de avaliação

### 5.1 Identidade

`snapshot_id = SHA-256("v0-snapshot-contract-v1|student|event|subject")[:32]`. `snapshot_key` é o posto canônico (estudante, subject, lote, evento) e é compartilhado pelas três camadas.

### 5.2 Alvo H = 1

`anchor_targets.target_status`:

- `H1_ELIGIBLE` com `y ∈ {0,1}`;
- `NO_PRIMARY_OUTCOME` (UNOBSERVED, AMBIGUOUS, NP5 ou quarentena da atribuição), com `y` nulo e o motivo registrado;
- `ATTRIBUTION_PENDING` (estado previsto pelo contrato; zero ocorrências na revisão v1).

### 5.3 Janela verde e ordem parcial (D2)

A janela é inclusiva da âncora: a posição 1 é o outcome da âncora, e os seguintes são outcomes admissíveis do mesmo estudante × subject. Não entram tokens, outros subjects, exposições sem y nem intervalos de calendário.

| Regra | Ordem dentro do lote de dias exatos | Papel |
| --- | --- | --- |
| `SESSION_INDEX_PARTIAL_ORDER_V1` | índice de exercício do provedor dentro da mesma sessão auditada; outras sessões ou sessões não verificadas ficam sem ordem | **primária** (D2) |
| `ANCHOR_INCLUSIVE_SUBSEQUENT_BATCHES_V1` | nenhuma | controle de sensibilidade |

- **Auditoria de sessão** ([`ordering.py`](../src/buildarticle/data/v0/ordering.py)). Uma sessão só é confiável quando atende a todas as condições:
  - pertence a um único estudante;
  - todas as tentativas estão posicionadas;
  - os índices são únicos;
  - `days` nunca diminui com o índice;
  - a ordem do arquivo do provedor sempre cresce com o índice.

  Sessões reprovadas ficam sem ordem. Resultado em v1: 57.870/57.870 sessões verificadas.
- **Lote da âncora:**
  - outcomes da mesma cadeia com índice maior são `ANCHOR_BATCH_SUCCESSOR` e ganham posição;
  - os de índice menor são `ANCHOR_BATCH_PREDECESSOR` e ficam excluídos;
  - os sem precedência estabelecida são `ANCHOR_BATCH_TIE` e ficam excluídos, sem gerar ambiguidade (mesma convenção da regra conservadora).
- **Lotes posteriores:** um lote de uma só cadeia verificada é totalmente ordenado. Um lote com várias cadeias forma um bloco não ordenado de `k` posições.
- **Status por H:**
  - `COMPLETE`: a fronteira coincide com o fim de um passo ordenado ou de um bloco;
  - `ORDER_AMBIGUOUS`: a fronteira corta um bloco não ordenado;
  - `INCOMPLETE_HORIZON`: há menos de H outcomes, e H nunca é encurtado;
  - `ATTRIBUTION_PENDING`: um outcome pendente antecede a fronteira;
  - `NOT_ELIGIBLE_ANCHOR`: a âncora não tem y.
- `window_members` guarda, por regra, os membros até a posição 10 (o bloco de fronteira entra inteiro), com papel, lote, posto do lote e faixa de posições `[pos_lo, pos_hi]`. Com isso, H(P) ∈ 5..10 e H_budget podem ser resolvidos depois da inferência sem nova reconstrução.

### 5.4 Exemplo sintético (especificação §6 V0)

A sequência totalmente ordenada 0,1,0,1,0,0,1 é coberta em `tests/test_v0_snapshots.py`. O snapshot anterior ao terceiro resultado usa só os dois primeiros. Para ele, H=1 é y = 0 e a janela H=5 é (0,1,0,0,1). Os snapshots seguintes não alteram o anterior.

## 6. Interfaces ([`store.py`](../src/buildarticle/data/v0/store.py))

```python
from buildarticle.data.v0.store import (
    ObservableHistory,
    PredictionInputs,
    PredictionSnapshot,
    ValidationEvaluation,
    revision_dir,
)

d = revision_dir("v1")
with PredictionInputs(d) as p:  # authorizer: no ATTACH, only the input tables
    ids, X = p.numeric_matrix()  # C1 order [alpha, e_star, v, t], m=5, h=7
    ids, X10 = p.numeric_matrix(m=10.0, h=30.0)  # authorized grid only
    rows = p.pair_snapshots(student, subject)
with ObservableHistory(d) as h:
    same_subject = h.prefix(snapshot_id)  # strictly earlier batches, same subject
    whole_student = h.prefix(snapshot_id, all_subjects=True)  # for comparators
with ValidationEvaluation(d) as ev:
    targets = ev.h1_targets()  # {snapshot_id: y} for H1_ELIGIBLE
    status, members = ev.window(snapshot_id, 5)  # primary rule; rule=... for the control
    coverage = ev.coverage(10)
    joined = list(ev.associate(predictions, horizon=1))  # future PredictionSnapshot -> y
    horizon, status, outcomes = ev.adaptive_window(prediction)  # H(P) = 5 + round(5(2p-1)^2)
```

`PredictionInputs` não expõe nada disto:

- `y` e `target_status`;
- a duração da resposta atual;
- estados de atribuição;
- contagens futuras e elegibilidade de horizonte.

Os testes verificam que `ATTACH` é negado e que tabelas de avaliação são inacessíveis. `PredictionSnapshot` (`model_version`, `preprocessing_version`, X transformado, `p`, proveniência) é só o contrato futuro: a V0 não cria nenhum.

CLI:

```text
uv run python scripts/v0_materialize.py materialize v1
uv run python scripts/v0_independent_qa.py v1 data/reports/v0_independent_qa.json
uv run python scripts/v0_reports.py v1 data/reports/v0_validation_report.json
uv run python scripts/v0_engine_equivalence.py data/reports/v0_engine_equivalence.json
uv run python scripts/v0_attribution.py g66-status   # D1 driver (a1-*, g66-*)
```

## 7. Dicionário de dados (colunas principais)

### `event_ledger` (uma linha por tentativa, 147.804)

| Grupo | Campos |
| --- | --- |
| Identidade | `event_id`, `student_id`, `exercise_id`, `prompt_key`, `session_id`, `exercise_index` |
| Partição | `source_partition` (arquivo do provedor, proveniência) e `project_partition` (sempre `PROJECT_VALIDATION`) |
| Tempo | `replay_order`, `source_order`, `days`, `days_original`, `tied_with_previous`, `causal_batch_index`, `temporal_status` |
| Item | `session_type`, `format`, `n_tokens` |
| Atribuição | `route`, `pattern_fp`, `quarantine_reason` |
| Duração | `raw_response_seconds`, `response_time_original`, `effective_duration`, `duration_status` |
| Contagens | `n_candidate_subjects`, `n_p30_exposures`, `n_supervised_targets`, `n_pending_targets` |

`route` vale `FULLY_CORRECT_DETERMINISTIC`, `ERROR_SEMANTIC`, `NO_CANDIDATES`, `INHERITED_STRUCTURAL_QUARANTINE` ou `A1_SOURCE_QUARANTINED`.

### `subject_history` (uma linha por (estudante, evento, subject))

| Grupo | Campos |
| --- | --- |
| Chave | `student_id`, `subject_id`, `causal_batch_index`, `event_id` |
| Máscaras | `p30_mask`, `exposure_confirmed`, `primary_mask`, `supervised`, `np5` |
| Outcome | `y`, `raw_state`, `raw_assessability`, `unavailable_reason` |
| Proveniência | `attribution_policy`, `attribution_origin`, `attribution_model`, `pattern_fp`, `attribution_pending` |
| Efeito | `updates_recency` (E\*), `updates_duration` (T), `updates_outcome` (alpha, V) |

`attribution_origin` vale `CACHE_G66_SEMANTIC`, `DETERMINISTIC_CORRECT`, `V0_SEMANTIC_ATTRIBUTION`, `ATTRIBUTION_QUARANTINED` ou `PENDING_SEMANTIC_ATTRIBUTION`.

### `input_snapshots` / `numeric_snapshots`

As colunas estão em `schema.INPUT_COLUMNS`:

- **identidade:** chave, `snapshot_id`, estudante, subject, lote, evento;
- **item pré-resposta:** exercício, sessão, índice, dias, partição do provedor, tipo de sessão, formato;
- **features factuais com status:** `alpha`, `alpha_status`, `e_star`, `e_status`, `v_raw`, `v_availability_reason`, `v_corrected` (sensibilidade, fora de X), `t_raw`, `t_availability_reason`;
- **contadores:** os da §4;
- **histórico:** `history_pending_outcomes`, `history_pending_source_events`, `history_status`.

`numeric_snapshots` tem `alpha`, `e_star`, `v`, `t` (finitos, ordem C1), `v_imputed` e `t_imputed`.

### `anchor_targets`, `window_members`, `horizon_status`

`anchor_targets` tem:

- identidade e âncora: chave, `snapshot_id`, estudante, subject, evento, lote, sessão, índice e `order_chain` (`s:<sessão>` se verificada);
- alvo e proveniência: `target_status`, `y`, `raw_state`, `unavailable_reason`, política, origem, modelo, `pattern_fp`.

`window_members` tem chave, `rule`, `member_key`, `role`, `batch_index`, `batch_rank`, `pos_lo` e `pos_hi`.

`horizon_status` tem chave, `rule`, `h1..h10` e contadores. Os contadores são outcomes posteriores, lotes, pendências e empates não ordenados do lote-âncora.

## 8. Rastreabilidade C1/C2 → V0

| Regra | Origem | V0 | Verificação |
| --- | --- | --- | --- |
| Grão estudante × tentativa × subject | C1-A | `subject_history`, chave única | QA: duplicatas 0, 1:1 snapshot/alvo |
| Exposição vs outcome | C1-B, ADR-0024 D | motor C2 (`updates_*`) | testes de exposição sem y; QA recomputa todos os contadores |
| R removido | C1-C, ADR-0023 | `MODEL_FEATURES = P_FEATURES` | QA: colunas de `numeric_snapshots` |
| Duração | C1-D, C1.1 | `effective_duration` (constante de treino) | testes de negativo e nulo; QA de T |
| Lote atômico (dias exatos) | C1-E | `replay_student` | testes de permutação, irmãos e empate |
| V por transições identificáveis | C1-F | `SubjectState.close_outcome_group` | QA: transições e alternâncias |
| alpha com π global, m = 5 | C1, ADR-0024 B | `features.alpha` com π_train | QA: alpha em todos os snapshots; cold start = π |
| E\* com h = 7, 1ª exposição = 0 | C1 | `features.e_star` | QA: Δ e E\* |
| Fills de T e V | ADR-0024 C | constantes do manifesto C2 | QA: projeção numérica |
| Snapshot imutável | Espec. §6 | `input_snapshots` sem colunas de avaliação | testes de vazamento; QA de isolamento |
| H = 1 primário; H 3, 5, 10, H(P) | Espec. §§6, 11.1 | `anchor_targets`, `horizon_status` | QA: 1:1 e status H1..H10 nas duas regras |
| Janelas sem encurtamento, censura reportada | Espec. §11.1 | `INCOMPLETE_HORIZON`, `ORDER_AMBIGUOUS` | testes sintéticos; relatório de cobertura |
| Ordem dentro do lote só na janela verde | D2 (ADR-0025) | `ordering.py` + `build_window` | QA: auditoria recomputada, sem precedência artificial |

## 9. Handoff para treino e avaliação de P

1. **Treino (gate separado, não autorizado):** use `C2Store.global_matrix()` (PROJECT_TRAIN, `alpha_loso`) e ajuste o escalonamento e a regressão logística só no treino.
2. **Inferência de validação:** `PredictionInputs(revision_dir("v1")).numeric_matrix(m, h)` dá X na ordem C1. Aplique o scaler congelado sem refit, gere `p` e persista `PredictionSnapshot` imutáveis.
3. **Seleção de hiperparâmetros:**
   - m ∈ {2, 5, 10} e h ∈ {1, 7, 30} vêm de `numeric_matrix(m, h)`, sem reconstrução;
   - C, η e λ são escolhidos só na validação, nunca no teste.
4. **Métricas** (protocolo já definido, fora da V0): `ValidationEvaluation.h1_targets()` e `associate()`.
   - **Primária:** Log Loss micro em H=1 com clipping de 1e−6.
   - **Co-métricas:** Brier e calibração em 10 quantis.
   - **Baseline:** alpha suavizado, que é a própria coluna `alpha` do snapshot.
   - **Agregação:** macro por estudante após a média por subject; faixas de n por `n_outcomes`.
   - **Incerteza:** bootstrap de 2.000 estudantes, IC de 95%.
   - **Horizontes:** H = 3, 5, 10 e H(P) via `window` e `adaptive_window`; a cobertura e a censura vêm de `coverage`. O resultado primário usa `SESSION_INDEX_PARTIAL_ORDER_V1`, e a sensibilidade usa `ANCHOR_INCLUSIVE_SUBSEQUENT_BATCHES_V1`.
5. **SGD online:** a adaptação online fica fora da V0 e usa uma unidade causal já aprovada para SLAM.
