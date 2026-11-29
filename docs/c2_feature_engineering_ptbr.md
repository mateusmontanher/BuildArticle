# C2 · Especificação de engenharia de features e dicionário de dados

**Versão `c2-features-v1`**, implementando o contrato congelado `c1-p-contract-v1` (fingerprint `60473810…`). As decisões residuais estão em [ADR-0024](adr/ADR-0024-c2-residual-feature-decisions.md) e no [manifesto de decisões](../data/manifests/c2_residual_decisions_v1.json). Os resultados, a reconciliação e a QA estão no [relatório de fechamento](c2_closure_ptbr.md).

## 1. Escopo e limites

A C2 transforma as observações G6.7/G7 da população PROJECT_TRAIN (Policy B) em históricos causais por estudante × subject. Para cada observação supervisionada P30, calcula quatro features determinísticas, `X = [alpha, e_star, v, t]`, e guarda o alvo binário `y` (1 = erro, 0 = acerto) separado de X.

A C2 não treina, calibra, avalia nem escala modelos. Não reclassifica subjects, não altera máscaras, rótulos, taxonomia ou fingerprints G1–G7/C1. Não acessa registros PROJECT_VALIDATION/PROJECT_TEST, não une STAPLE aos históricos SLAM, não chama serviços externos e não sintetiza outcomes.

## 2. Entradas (todas verificadas por SHA-256 antes da leitura)

| Entrada | Papel | Fingerprint |
|---|---|---|
| `g67/v1/observations.sqlite3` | Eventos, observações evento × subject, outcome primário | físico `ed4b562e…`, lógico `114c2f98…` |
| `c064_g7_mask_train_primary_v1.json` | Máscara P30 (22 subjects) | `6f1bbec5…`; política P30 `ab383e93…` |
| `split-v1.csv` + whitelist Policy B | Isolamento por estudante | `6f86705c…`; whitelist `84f383e5…` |
| Overlay C1.1 (`negative_duration_overlay.csv` + manifesto) | 15 durações negativas → média 14.340.321/522.827 s | `7e630705…` / `1458e3d2…` |
| `c1_contract_v1.json` | Contrato, ordem das features | `b3e39852…` |
| `c064_g68_closure_manifest.json`, política G7 | Rastreabilidade | `1eadd66a…`, `f15ebe77…` |

O acesso é *fail-closed* ([`access.py`](../src/buildarticle/data/c2/access.py)): (1) hashes físicos; (2) fingerprints da política P30 e do contrato C1 recalculados; (3) G6.7 aberto `mode=ro&immutable=1`, `query_only`, com fingerprint lógico registrado e recalculado; (4) a projeção de identidade dos eventos (evento, estudante, proveniência, ordem de replay) é reconciliada 1:1 com a whitelist PROJECT_TRAIN **antes** de qualquer coluna de outcome ser lida. A computação e a escrita ocorrem dentro do `outcome_guard.outcome_audit()`, que recusa abrir arquivos de validação/teste, arquivos brutos do provedor e demais fontes registradas.

## 3. Arquitetura Estudante → Subject → Dataset

```text
PROJECT_TRAIN (1.815 estudantes)
  estudante u
    subject c
      exposure_history   (view exposure_history: exposições P30 confirmadas, com ou sem y)
      supervised_history (view supervised_history: outcomes primários P30)
      feature_dataset    (feature_rows: um snapshot pré-lote por observação supervisionada)
  global_training_matrix = união disjunta de todos os D(u,c)  (model_rows/model_x/model_y)
```

Persistência: uma revisão SQLite restrita, `data/processed/m1_1_c2/restricted/v1/c2_features.sqlite3`, fora do Git. As tabelas usam a chave primária `(student_id, subject_id, causal_batch_index, event_id)`, que é ao mesmo tempo o índice de recuperação de cada D(u,c) e a ordem cronológica. Nenhum par estudante × subject é criado sem exposição real.

## 4. Grão e identidade

- **Tentativa real:** `event_id` (uma linha em `event_ledger`). `exercise_id` é o item canônico G1, que pode se repetir em tentativas distintas. Repetições são eventos distintos, cada um com sua duração.
- **Observação:** `(student_id, event_id, subject_id)`, única. Um exercício multilabel gera uma observação por subject candidato.
- **Exposição confirmada** (`G67_OBSERVATION_IN_P30_PLACED`): linha de observação G6.7 com subject em P30 e tentativa com posição temporal. A linha G6.7 é o vínculo A1 *source-only* validado de uma tentativa sem quarentena. A view G6.7 marca `exposure = 1` em toda linha; quarentena e eventos sem candidato não têm linhas.
- **Observação supervisionada:** exposição confirmada com `primary_y` não nulo (máscara primária G6.8 ∧ P30). NP5, `UNOBSERVED`, `AMBIGUOUS` e demais estados sem outcome nunca geram alvo.
- **Sessão / índice:** recuperados do `event_id` (caracteres nativos 1–8 e 9–10). São metadados e nunca estabelecem precedência causal.

## 5. Protocolo causal (C1-E)

Um **lote causal** é o conjunto das tentativas de um estudante no mesmo valor exato de `days` (comparação decimal exata do texto original). `causal_batch_index` é o posto (1, 2, …) desse valor entre as tentativas do estudante, calculado sobre o ledger completo. IDs estáveis só serializam linhas dentro do lote.

```text
para cada estudante:
    estados por subject vazios
    para cada lote em ordem crescente de days:
        congelar estados pré-lote
        emitir snapshot de cada observação supervisionada do lote a partir do estado congelado
        aplicar atomicamente: exposições (E*), durações elegíveis (T), outcomes (alpha, V)
```

| Situação da observação | E* futuro | T futuro | alpha/V futuros | Linha supervisionada |
|---|---|---|---|---|
| Exposição P30 + y + duração válida/imputada | sim | sim | sim | sim |
| Exposição P30 + y + duração ausente | sim | não | sim | sim |
| Exposição P30 sem y + duração válida/imputada | sim | sim | não | não |
| Exposição P30 sem y + duração ausente | sim | não | não | não |
| Fora de P30 / quarentena / sem candidato | não | não | não | não |

Eventos sem posição temporal válida permaneceriam no ledger como `TEMPORALLY_UNPLACED`, com `causal_batch_index = 0`, sem histórico nem predição. Na população atual há zero eventos nessa situação.

## 6. Definições matemáticas

Todos os contadores se referem ao prefixo admissível de (u, c): os lotes com `days` estritamente menor que o do alvo.

**alpha:** `alpha = (n_errors + m·π) / (n_outcomes + m)`, com `m = 5` lido de `tunable_hyperparameters.classical.prior_strength_m`. Com `n_outcomes = 0`, alpha = π (`COLD_START_PRIOR`). O valor de π segue a decisão B do ADR-0024. As duas variantes ficam guardadas na camada factual: `alpha` com π_train global = 110.244/1.291.189 e `alpha_loso` com π₋ᵤ = (E − Eᵤ)/(N − Nᵤ).

**E\*:** `E* = 1 − 2^(−Δ/h)`, com `h = 7` dias (`half_life_days`) e Δ = `days` do alvo − `days` da última exposição confirmada anterior, calculado em decimal exato. Sem exposição anterior, E\* = 0 com `e_status = FIRST_EXPOSURE` e `delta_days = NULL`. Δ ≤ 0 com exposição anterior é impossível por construção (lotes estritamente ordenados), e um Δ negativo é violação de integridade.

**V (primário, C1-F):** os outcomes de (u, c) são agrupados por `days` exato. A fronteira entre dois grupos consecutivos não vazios é uma transição identificável somente se ambos têm exatamente um outcome. Para `n_outcomes < 2`, V = 0 (`COLD_START_N_LT_2`). Para `n ≥ 2` e `n_valid_transitions = 0`, `V_UNAVAILABLE_NO_IDENTIFIABLE_TRANSITION` (NULL na camada factual). Caso contrário, V = `n_alternations / n_valid_transitions`. Vale a identidade `n_outcomes − 1 = n_valid_transitions + n_tie_excluded_boundaries + n_internal_tied_outcomes`. Exposições sem y não entram na sequência.

**V_corrected (sensibilidade, fora de X):** `V − 2p(1 − p)`, com `p = n_errors / n_outcomes`. Vale 0 em cold start e NULL quando V está indisponível.

**T:** `T = sum_response_times / n_response_times`, em segundos, sobre as exposições anteriores com duração elegível. A duração é da tentativa inteira, após o overlay C1.1 aplicado por `event_id` antes da expansão. Ela é compartilhada sem divisão entre subjects irmãos e contada uma vez por (tentativa, subject). Nulos originais não entram na soma nem no denominador. Os 15 negativos imputados entram, contados em `n_imputed_response_times`. Sem duração anterior, `T_UNAVAILABLE_NO_PRIOR_DURATION` (NULL).

**Precisão:** a soma de durações usa frações exatas e as diferenças de `days` usam decimais exatos. Cada valor sofre um único arredondamento para double, independente da ordem de serialização. π, π₋ᵤ e a média C1.1 são razões exatas arredondadas uma vez.

## 7. Camadas factual e de modelo

`feature_rows` (view `features`) guarda os valores factuais, com NULL + razão para os indisponíveis, mais todos os contadores. A projeção de modelo (`model_x`) tem exatamente quatro colunas finitas na ordem C1. Os preenchimentos de T e V indisponíveis seguem a decisão C do ADR-0024, ajustados só no treino e registrados em `preprocessing`. O alvo fica em `model_y` e as flags de imputação em `model_imputation`, ambos fora de X. Não há escalonamento: as unidades naturais são preservadas e o *scaling* pertence ao treino.

## 8. Dicionário de dados

### `event_ledger` (uma linha por tentativa)

| Campo | Significado |
|---|---|
| `event_id`, `student_id`, `exercise_id` | Tentativa, estudante (referência Policy B), item canônico G1 |
| `session_id`, `exercise_index` | Sessão nativa e índice no ID da tentativa (metadados) |
| `source_partition` | Arquivo do provedor (`train`/`dev`/`test`): proveniência, não split |
| `project_partition` | Sempre `PROJECT_TRAIN` |
| `replay_order`, `source_order` | Ordem de replay Policy B e ordinal G1 (serialização apenas) |
| `days`, `days_original` | Coordenada relativa em dias (numérica e texto exato) |
| `tied_with_previous` | Flag G1 herdada (`days_tie`) |
| `causal_batch_index`, `temporal_status` | Lote causal (0 = não posicionável) e estado temporal |
| `route`, `terminal_status` | Rota de atribuição G6.7 (semântica, correta determinística, quarentena, sem candidatos) |
| `raw_response_seconds`, `response_time_original` | Duração bruta G6.7 (negativos preservados) e texto original |
| `effective_duration`, `duration_status` | Duração após overlay: `VALID`, `IMPUTED_NEGATIVE_C1_1`, `MISSING_ORIGINAL` |
| `n_candidate_subjects`, `n_p30_exposures`, `n_supervised_targets` | Contagens por tentativa |

### `subject_history` (uma linha por observação evento × subject, P30 ou não)

`p30_mask`, `exposure_confirmed`, `primary_mask`, `supervised`, `y` (primário G6.8), `np5`, `raw_state`, `unavailable_reason`, `attribution_policy` (`ABSTAIN` ou `OPTIMISTIC_DETERMINISTIC_CORRECT`), `attribution_model`, e os indicadores do que a linha atualiza: `updates_recency` (E\*), `updates_duration` (T) e `updates_outcome` (alpha/V). As views `exposure_history` e `supervised_history` filtram essa tabela.

### `feature_rows` / `features` (D(u,c) factual)

| Grupo | Campos |
|---|---|
| Chaves e tempo | `student_id`, `subject_id`, `causal_batch_index`, `event_id`, `exercise_id`, `session_id`, `exercise_index`, `days`, `days_original`, `source_order` |
| Partição e máscaras | `source_partition`, `project_partition`, `primary_mask`, `p30_mask`, `exposure_confirmed` |
| Rótulo | `label_provenance`, `raw_state`, `attribution_model`, `y` |
| Features | `alpha`, `alpha_loso`, `alpha_status`, `e_star`, `e_status`, `v_raw`, `v_availability_reason`, `v_corrected`, `t_raw`, `t_availability_reason` |
| Contadores | `n_outcomes`, `n_errors`, `n_exposures`, `last_exposure_days`, `delta_days`, `n_outcome_groups`, `n_valid_transitions`, `n_alternations`, `n_tie_excluded_boundaries`, `n_internal_tied_outcomes`, `n_response_times`, `sum_response_times`, `n_imputed_response_times`, `cold_start_outcome` |
| Versão (view) | `feature_contract_version`, `source_fingerprint` |

### `pair_manifest` (um por histórico estudante × subject)

`n_exposures`, `n_exposure_only`, `n_rows`, `n_errors`, `n_correct`, `n_cold_start_rows`, `n_v_available`, `n_v_unavailable`, `n_t_available`, `n_exposure_batches`, `first/last_batch`, `first/last_days`, `first/last_supervised_days`, `supervised_coverage` (linhas/exposições) e `logical_sha256` (hash das linhas factuais do par).

### Projeção de modelo

`model_rows(row_id, student_id, subject_id, causal_batch_index, event_id)`, numerada na ordem canônica · `model_x(row_id, alpha, e_star, v, t)` · `model_y(row_id, y)` · `model_imputation(row_id, v_imputed, t_imputed)` · `preprocessing(key, value)`, com π, decisões, preenchimentos, m e h · `student_prior` (π₋ᵤ por estudante).

## 9. Interface local

```python
from buildarticle.data.c2.store import C2Store

with C2Store() as s:  # exige status COMPLETE e ordem C1
    s.pairs()  # [(student, subject), ...]
    s.exposure_history(u, c)  # histórico de exposição cronológico
    s.supervised_history(u, c)
    s.feature_dataset(u, c)  # D(u,c) factual
    X, y = s.model_dataset(u, c)  # D(u,c) pronto para o modelo
    X, y = s.global_matrix()  # união global, ordem canônica
    s.export_pair_csv(u, c, path)  # só dentro de data/processed/m1_1_c2/restricted/exports
```

CLI: `scripts/c2_materialize.py materialize | export STUDENT SUBJECT OUT.csv`.

## 10. Rastreabilidade C1 → C2

| C1 | Regra | Implementação | Verificação |
|---|---|---|---|
| C1-A grão | estudante × tentativa × subject elegível | `subject_history`/`feature_rows`, chave única | QA: duplicatas 0; reconciliação |
| C1-B exposição vs outcome | exposição atualiza E\*/T; só outcome primário atualiza alpha/V | `engine.replay_student`, passo 3 | testes `exposure_without_outcome`, `spec_multilabel`; re-derivação SQL |
| C1-C R removido | R fora de P | `MODEL_FEATURES = P_FEATURES` | teste de contrato; QA: colunas de `model_x` |
| C1-D duração | overlay de 15 negativos; nulos preservados; sem divisão | `load_ledger`, `Exposure.duration` | QA: 522.827/15/12.796; teste multilabel 12 s |
| C1-E empates e atomicidade | lote = mesmo `days` exato; estado pré-lote compartilhado | `replay_student` | testes de permutação e empate; QA: lotes sem divergência |
| C1-F V | transições só entre grupos unitários consecutivos; V_corr à parte | `SubjectState.close_outcome_group` | tabela de aprovação C1 reproduzida em teste; QA SQL |
| alpha | `(e + m·π)/(n + m)`, π de treino | `features.alpha`, `PriorTotals` | QA: π e π₋ᵤ recalculados |
| E\* | `1 − 2^(−Δ/h)`, primeira exposição 0 | `features.e_star` | testes; QA Δ e E\* |
| T | média das durações anteriores; indisponível sem histórico | `features.t_raw` | testes; QA SQL |
