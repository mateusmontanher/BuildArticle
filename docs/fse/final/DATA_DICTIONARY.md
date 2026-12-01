# FSE `fse-100d-r2-v1` — Dicionário de dados

Dicionário campo a campo de todos os tipos de arquivo do bundle. Caminhos são relativos à raiz do
bundle descompactado. Os campos foram conferidos contra os arquivos reais do run (inspeção
somente leitura em 2026-12-01) e contra o código que os escreve; quando um campo ou valor
permitido existe no código mas **não foi observado** nos dados, isso está marcado como
*não observado*. Este documento descreve estrutura e semântica; não apresenta resultados de
desempenho.

Tipos: `int`, `float`, `str`, `bool`, `null`, `obj` (objeto JSON), `list`. `hex64` = string de 64
caracteres hexadecimais minúsculos (SHA-256). "Canônico" = ver §0.3.

---

## 0. Convenções gerais

### 0.1 Outcomes

| Conceito | Codificação |
|---|---|
| `y` (qualquer campo `*_y`, `y`, `outcome`) | **`1` = INCORRECT (erro)**, `0` = CORRECT, `null` = NOT_ASSESSABLE (nunca convertido em 0) |
| `intended_y` | Outcome **pretendido**, sorteado pelo simulador a partir do estado latente antes da renderização. Sempre 0 ou 1. |
| `observed_y` | Outcome **observado**: correção STAPLE congelada (`lp-correction-v1`) aplicada ao texto renderizado pelo Haiku. É o outcome científico usado para avaliar preditores e para atualizar o estado. `null` somente se `observed_status = NOT_ASSESSABLE` (*não observado* neste run). |
| `observed_status` | `CORRECT` (y=0), `INCORRECT` (y=1), `NOT_ASSESSABLE` (y=null; *não observado*) |
| `divergence` | `true` quando `observed_y ≠ intended_y` |
| Atribuição | `target-only-v2`: o outcome vale só para o subject-alvo (`subject_id`); tags secundárias não recebem outcome |
| Escores de predição | Em todos os modelos, **escore maior = maior risco de erro** (ver §4.2) |

### 0.2 Tempo

| Campo | Significado | Unidade |
|---|---|---|
| `elapsed_day` | Dia de calendário da lição, contado a partir do dia 1 da trajetória. Eixo primário dos marcos (50, 100). | dia (int ≥ 1) |
| `lesson_index` | Posição ordinal da lição na sequência do aprendiz (1, 2, …). | ordinal (int ≥ 1) |
| Relação | No calendário diário `lesson_index = elapsed_day`. No irregular, `lesson_index < elapsed_day` em geral (45 ou 52 lições até o dia 100). Nunca use um no lugar do outro. | |
| `lesson_timestamp_s`, `prediction_timestamp_seconds` | `(elapsed_day − 1) × 86400 + 32400`: segundos desde 00:00 do dia 1; a lição começa às 09:00 simuladas. O instante de predição é o início da lição predita. | s (int) |
| `timestamp_s` (exposição) | `lesson_timestamp_s` + deslocamento intra-lição: soma das durações simuladas anteriores arredondadas (meia unidade para cima) + 5 s por tentativa | s (int) |
| `duration_s` | Duração **simulada** da resposta; não é medida física | s (float) |
| `usage_gap` | Dias desde a lição anterior: `elapsed_day(k) − elapsed_day(k−1)`; `null` na lição 1 | dias (int ≥ 1) |
| `target_gap` | Dias desde a última prática **avaliável** do mesmo subject como alvo, medida antes da lição; `null` na primeira exposição ao subject. Várias exposições do subject na mesma lição compartilham o mesmo valor. | dias (int ≥ 1) |
| Campos legados `day`/`as_of_day` | Em `state_dNNN.json` (`day_completed`, `last_lesson_trace[].day`) e em `predictions.P_FULL.day`, **`day` é o índice da lição**, não o dia de calendário (convenção herdada do LP1). Já `subjects.*.last_day` e `gap_days` estão em dias de calendário. | |
| `*_utc`, `at_utc` | Relógio de parede real (ISO 8601, UTC) da execução; não faz parte da simulação | — |

### 0.3 Hashes e JSON canônico

- **JSON canônico** (`sha256_of_json`): `json.dumps(obj, sort_keys=True, separators=(",", ":"),
  ensure_ascii=False)` codificado em UTF-8; `allow_nan=False` nos commits.
- Campos `*_sha256` "do documento" (`spec_sha256`, `record_sha256`, `seal_sha256`, `row_sha256`)
  = SHA-256 do JSON canônico do documento **sem** o próprio campo.
- `seal_file_sha256` (em `HANDOFF_FSE1.json`) e `trajectory_seal_sha256` (nos commits) = SHA-256
  dos **bytes** de `seal.json` (arquivo indentado). É diferente de `seal_sha256`.
- `state_sha256` = SHA-256 dos bytes de `state_dNNN.json` (o arquivo já é JSON canônico, sem
  quebra de linha final).
- Cadeia de estados: `state_chain_sha256(k) = sha256_of_json({"lesson_index": k, "prev":
  state_chain_sha256(k−1), "state_sha256": state_sha256(k)})`; o elo da lição 1 usa como `prev`
  o valor `sha256_of_json({"lesson_index": 0, "prev": null, "state_sha256":
  initial_state_sha256})`.
- Envelope de commit de predição: `sha256 = SHA-256(json.dumps(body, sort_keys=True,
  separators=(",", ":"), ensure_ascii=False, allow_nan=False))`; o arquivo contém o JSON
  canônico de `{"body", "sha256"}` seguido de `\n`.
- Envelope de avaliação: `sha256 = SHA-256(json.dumps(body, sort_keys=True, separators=(",",
  ":"), allow_nan=False))` (com `ensure_ascii` padrão `True`).
- `request_key` (chamada paga) = `sha256_of_json({"route", "model_id", "config_fingerprint",
  "body_sha256"})`, com `body_sha256` = SHA-256 dos bytes exatos do corpo HTTP enviado.
- Ledger: `row_hash = sha256_of_json({id, prev_hash, at_utc, kind, route, component,
  request_key, run_id, status, reserved_usd, settled_usd, detail})`, com `detail` como a string
  JSON canônica armazenada; `prev_hash` do primeiro evento = 64 zeros.

### 0.4 Identificadores

| Campo | Formato | Exemplo |
|---|---|---|
| `trajectory_id` (`TID`) | `<célula>-R<réplica>` | `A2-R1` |
| `cell` | `A1` (A diário), `A2` (A irregular), `D1` (D diário), `D2` (D irregular) | `D1` |
| `profile`, `profile_key`, `profile_id` | `A`, `D` | `A` |
| `calendar` | `daily`, `irregular` | `irregular` |
| `replica`, `replicate` | `1`, `2` | `2` |
| `lesson_id` | `<TID>/L<NNN>` | `A2-R1/L002` |
| `event_id` | `<lesson_id>/p<PP>` (posição 00–07) | `A2-R1/L002/p00` |
| `subject_id` | id canônico da taxonomia `c064-shared-es-en-v2.1`, `<domínio>.<subject>`; 21 elegíveis | `determiners.articles` |
| `exercise_id` | hex64 do exercício no banco STAPLE congelado | — |
| Arquivos | `dNNN` = lição NNN (FSE-1); `state_d000` = estado inicial; `LNNN` = âncora NNN (FSE-2) | `d045.json`, `L045.json` |

### 0.5 Formatos tabulares

- CSV UTF-8, separador vírgula, `\n`. Valor ausente = célula vazia.
- Tabelas do FSE-2 (`raw/fse2/tables`): booleanos escritos `True`/`False` (Python). Tabelas do
  FSE-3 (`processed/fse3/tables`): `true`/`false`; floats na representação mais curta que
  reproduz o valor (`repr`).
- Exportações CSV dos ledgers: `NULL` → vazio; BLOB → hexadecimal.
- `raw/fse2/cache_rejected/pass<N>/manifest.json` foi escrito pelo PowerShell 5.1 em UTF-8 **com
  BOM**; leia com `utf-8-sig`.

---

## 1. FSE-1 — `raw/fse1/`

### 1.1 `raw/fse1/trajectories/generation/manifest.json` (`fse-generation-manifest-v1`)

| Campo | Tipo | Significado / valores |
|---|---|---|
| `format` | str | `fse-generation-manifest-v1` |
| `api_calls` | int | `0`: nenhuma chamada de API pela geração |
| `attribution_version` | str | `target-only-v2` |
| `engine_version` | str | `fse-engine-v1` |
| `max_attempts_per_lesson`, `max_retries_per_lesson` | int | 3 e 2 |
| `prompt_file`, `prompt_file_sha256` | str, hex64 | `simulator_prompt_v1.md` e seu hash |
| `prompt_version` | str | `lp-simulator-prompt-v1` |
| `steering_mode` | str | `INTENDED_OUTCOME` |
| `subagent_type` | str | `lp-student-simulator` |
| `system_prompt_sha256` | hex64 | Hash do prompt de sistema do simulador |

### 1.2 `generation/<TID>/spec.json` (`fse-trajectory-spec-v1`)

Fixado antes da geração e vinculado ao freeze por `spec_sha256`.

| Campo | Tipo | Significado |
|---|---|---|
| `format` | str | `fse-trajectory-spec-v1` |
| `trajectory_id`, `cell`, `profile_key`, `calendar`, `replica` | — | Identidade (§0.4) |
| `n_lessons` | int | 100 (diário), 45 ou 52 (irregular) |
| `elapsed_days` | list[int] | `elapsed_day` de cada lição, estritamente crescente, último = 100 |
| `elapsed_days_sha256` | hex64 | `sha256_of_json(elapsed_days)` |
| `agenda` | list[obj] | Uma entrada por lição: `lesson_index` (int), `sampled_subjects` (list[str], 4 subjects-alvo), `slots` (list[obj], 8 posições) |
| `agenda[].slots[]` | obj | `position` (0–7), `exercise_id` (hex64), `target_subject` (str), `all_tags` (list[str], 1–9 tags, inclui o alvo) |
| `agenda_sha256` | hex64 | Hash canônico da agenda |
| `eligible_subjects` | list[str] | 21 subjects elegíveis, ordenados |
| `bank_dir` | str | **Caminho absoluto** do banco STAPLE na máquina de execução (proveniência; não usado na reprodução do bundle) |
| `bank_fingerprint` | hex64 | Fingerprint do banco congelado |
| `corrector_version` | str | `lp-correction-v1` |
| `attribution_version` | str | `target-only-v2` |
| `memory_mode` | str | `NONE`: o simulador não tem memória longitudinal entre lições |
| `steering_mode` | str | `INTENDED_OUTCOME` |
| `outcome_seed` | int | Semente do sorteio de outcomes pretendidos (derivada de `MASTER_SEED = 20261130`, D-02) |
| `profile_fingerprint` | hex64 | Hash dos parâmetros do perfil |
| `initial_state_sha256` | hex64 | `sha256_of_json` do estado inicial (`private/<TID>/state_d000.json`) |
| `spec_sha256` | hex64 | Hash canônico do documento sem este campo |

### 1.3 `generation/<TID>/seal.json` (`fse-trajectory-seal-v1`)

| Campo | Tipo | Significado |
|---|---|---|
| `format`, `engine_version` | str | `fse-trajectory-seal-v1`, `fse-engine-v1` |
| `trajectory_id`, `cell`, `profile_key`, `calendar`, `replica`, `n_lessons` | — | Identidade |
| `outcomes_per_lesson` | int | 8 |
| `outcomes_total` | int | `n_lessons × 8` |
| `lesson_outcome_counts` | list[int] | 8 por lição |
| `last_elapsed_day` | int | 100 |
| `elapsed_days_sha256`, `agenda_sha256` | hex64 | Iguais aos do spec |
| `exposures_sha256` | hex64 | `sha256_of_json` da lista de todas as exposições, em ordem |
| `lesson_records_sha256` | hex64 | `sha256_of_json` da lista de `record_sha256` das lições |
| `state_chain_head_sha256` | hex64 | `state_chain_sha256` da última lição |
| `divergent_outcomes` | int | Número de exposições com `divergence = true` |
| `bank_fingerprint`, `corrector_version`, `attribution_version`, `steering_mode` | — | Como no spec |
| `seal_sha256` | hex64 | Hash canônico do selo sem este campo |

### 1.4 `generation/<TID>/attempts.jsonl` (ledger de tentativas)

Uma linha JSON canônica por evento, encadeada por hash; sem relógio de parede nem caminhos
absolutos (determinístico).

| Campo | Tipo | Significado |
|---|---|---|
| `seq` | int | 0, 1, 2, … sem lacunas |
| `event` | str | `request_written`, `response_received`, `response_accepted`, `divergence`, `lesson_committed`, `sealed` (observados); `response_rejected`, `transport_failure`, `halted` (existem no código; *não observados*) |
| `trajectory_id` | str | TID |
| `lesson_index` | int \| null | Lição; `null` no evento `sealed` |
| `attempt` | int \| null | Tentativa (todas as lições foram aceitas na tentativa 1); `null` em `sealed` |
| `content_sha256` | hex64 \| null | `request_written`: `request_core_sha256`; `response_received`/`response_accepted`: SHA-256 do texto da resposta; `lesson_committed`: `record_sha256`; `sealed`: `seal_sha256`; `divergence`: `null` |
| `detail` | str | Texto livre (ex.: `observed differs from intended at positions [4]`, `360 outcomes`) |
| `prev_row_sha256` | hex64 | `row_sha256` da linha anterior (64 zeros na primeira) |
| `row_sha256` | hex64 | Hash canônico da linha sem este campo |
| `prompt_file_sha256` | hex64 | Só em `request_written` |
| `state_chain_sha256`, `divergences` | hex64, int | Só em `lesson_committed` |
| `positions`, `count` | list[int], int | Só em `divergence`: posições divergentes e quantidade |

### 1.5 `generation/<TID>/lessons/dNNN.json` (`fse-lesson-record-v1`)

Registro comprometido da lição: é o histórico visível aos preditores (após a janela causal).

| Campo | Tipo | Significado |
|---|---|---|
| `format` | str | `fse-lesson-record-v1` |
| `trajectory_id`, `cell`, `lesson_index`, `elapsed_day` | — | §0.2/§0.4 |
| `lesson_timestamp_s` | int | §0.2 |
| `attempt_count` | int | Tentativa aceita (1 em todas as lições observadas) |
| `request_core_sha256` | hex64 | Hash do núcleo do request do simulador (§1.6) |
| `accepted_response_sha256` | hex64 | SHA-256 do texto da resposta aceita |
| `usage_gap` | int \| null | §0.2 |
| `prev_state_chain_sha256`, `state_chain_sha256` | hex64 | Elos da cadeia de estados (§0.3) |
| `state_sha256` | hex64 | SHA-256 de `private/<TID>/state_dNNN.json` |
| `divergences` | int | Exposições divergentes na lição (0–8) |
| `exposures` | list[obj] | 8 exposições, ordem de `position` |
| `record_sha256` | hex64 | Hash canônico do registro sem este campo |

`exposures[]`:

| Campo | Tipo | Significado / valores |
|---|---|---|
| `event_id`, `lesson_id`, `trajectory_id`, `cell`, `lesson_index`, `elapsed_day` | — | §0.4 |
| `timestamp_s` | int | §0.2 |
| `position` | int | 0–7 |
| `subject_id` | str | Subject-alvo da exposição (está sempre em `all_tags`) |
| `exercise_id` | hex64 | Exercício STAPLE |
| `all_tags` | list[str] | Todas as tags do exercício (alvo + secundárias) |
| `duration_s` | float | Duração simulada (s) |
| `intended_y`, `observed_y`, `observed_status`, `divergence` | — | §0.1 |
| `attempt_count` | int | Tentativa aceita |
| `correction_id` | hex64 | `sha256_of_json({trajectory_id, lesson_index, position, response_text_sha256, correction})` |
| `response_text_sha256` | hex64 | SHA-256 do texto da resposta desta posição |
| `usage_gap`, `target_gap` | int \| null | §0.2 |

### 1.6 `generation/<TID>/requests/dNNN_request.json` (`fse-simulator-request-v1`)

Request cego entregue ao subagente Haiku. Tentativas posteriores usariam o sufixo
`dNNN_request_a<N>.json` (*não observado*).

| Campo | Tipo | Significado |
|---|---|---|
| `format` | str | `fse-simulator-request-v1` |
| `lesson_index` | int | Lição |
| `steering_mode` | str | `INTENDED_OUTCOME` |
| `prompt_version`, `prompt_sha256` | str, hex64 | Versão e hash do prompt de sistema |
| `system_prompt` | str | Instruções de sistema do simulador |
| `lesson_instruction` | str | Persona + itens da lição (enunciado em inglês, tradução de referência, foco gramatical, descritor de maestria e outcome pretendido por posição). Contém texto STAPLE. |
| `expected` | list[obj] | Por posição: `position`, `exercise_id`, `intended_outcome` ∈ {`CORRECT`, `ERROR`} |
| `request_core_sha256` | hex64 | Hash canônico dos campos acima (núcleo idêntico entre tentativas) |
| `attempt` | int | Número da tentativa |
| `prompt_file`, `prompt_file_sha256` | str, hex64 | Arquivo de prompt e hash |
| `worker_instructions` | str | Instruções operacionais do subagente |
| `response_path` | str | **Caminho absoluto** onde o subagente gravou a resposta (proveniência) |

### 1.7 `generation/<TID>/responses/dNNN_response.json`

| Campo | Tipo | Significado |
|---|---|---|
| `responses` | list[obj] | 8 itens |
| `responses[].position` | int | 0–7 |
| `responses[].exercise_id` | hex64 | Deve coincidir com o request |
| `responses[].response_text` | str | Resposta em português renderizada pelo Haiku (corrigida depois pelo corretor STAPLE) |

### 1.8 `raw/fse1/trajectories/private/<TID>/state_dNNN.json` (`lp-simulator-state-v1`)

Estado latente **privado** do simulador após a lição NNN (`state_d000` = estado inicial, sem
`last_lesson_trace`). Nunca exposto a preditores; serve de verdade de base para diagnósticos.

| Campo | Tipo | Significado |
|---|---|---|
| `format` | str | `lp-simulator-state-v1` |
| `visibility` | str | `SIMULATOR_PRIVATE_NEVER_PUBLIC` |
| `trajectory_id`, `profile_id` | str | Identidade |
| `profile_fingerprint` | hex64 | Como no spec |
| `seed` | int | Igual a `outcome_seed` do spec |
| `attribution_version` | str | `target-only-v2` |
| `day_completed` | int | **Índice da lição** concluída (0 no estado inicial) |
| `subjects` | obj | Um objeto por subject elegível (21) |
| `subjects.<sid>.mastery` | float [0,1] | Maestria atual |
| `subjects.<sid>.floor` | float [0,1] | Piso de retenção |
| `subjects.<sid>.half_life_days` | float | Meia-vida de esquecimento (dias de calendário) |
| `subjects.<sid>.last_day` | int | `elapsed_day` da última prática como alvo (0 = nunca) |
| `subjects.<sid>.attempts`, `.correct`, `.errors` | int | Contagens acumuladas como alvo |
| `last_lesson_trace` | list[obj] | 8 itens (um por posição da lição NNN) |

`last_lesson_trace[]`:

| Campo | Tipo | Significado |
|---|---|---|
| `trajectory_id`, `profile_id`, `position`, `target_subject` | — | Identidade da exposição |
| `day` | int | **Índice da lição** (igual a `day_completed`) |
| `gap_days` | int | Lacuna em dias de calendário usada pelo modelo de retenção |
| `first_exposure` | bool | Primeira exposição ao subject |
| `recall_target` | float [0,1] | Probabilidade de recordação antes da prática |
| `p_correct` | float [0,1] | Probabilidade de acerto pré-lição; o erro latente da exposição é `1 − p_correct` |
| `descriptor` | str | Descritor de maestria mostrado ao simulador: `solid`, `partial`, `fragile`, `mostly-forgotten` |
| `intended_correct` | bool | `intended_y == 0` |
| `y`, `outcome_status` | int, str | Outcome observado (§0.1) |
| `duration_s` | float | Duração simulada |

### 1.9 `raw/fse1/HANDOFF_FSE1.json` (`fse1-handoff-checkpoint-v1`)

| Campo | Tipo | Significado |
|---|---|---|
| `format`, `updated_at_utc` | str | Formato e momento da última escrita |
| `run_id`, `freeze_id`, `freeze_sha256`, `commit` | str | Run, freeze FSE-0 e commit de código |
| `repository`, `run_directory`, `freeze_manifest`, `design_path`, `final_simulation_report` | str | **Caminhos absolutos** da máquina de execução |
| `status` | str | `COMPLETE` |
| `expected_trajectories`, `expected_lessons`, `expected_outcomes`, `committed_lessons`, `committed_outcomes` | int | 8, 594, 4.752 e contagens comprometidas |
| `trajectories.<TID>.status` | str | `SEALED` (o driver de replay também aceita `COMPLETE`, `SEALED_COMPLETE`) |
| `trajectories.<TID>.expected_lessons`, `committed_lessons`, `expected_outcomes`, `committed_outcomes` | int | Contagens por trajetória |
| `trajectories.<TID>.lesson_index`, `attempt`, `request_path`, `response_path` | null | Tentativa em aberto (nenhuma após a selagem) |
| `trajectories.<TID>.spec_sha256` | hex64 | Deve coincidir com `trajectory_specs` do freeze |
| `trajectories.<TID>.seal_file_sha256` | hex64 | SHA-256 dos bytes de `seal.json`: âncora retida usada pelo replay |
| `trajectories.<TID>.attempt_ledger_head_sha256` | hex64 | `row_sha256` da última linha de `attempts.jsonl` |
| `renderer` | obj | `provider` (`Claude Code subagent`), `model` (`haiku`), `resolved_model_identity` (`UNKNOWN_UNTIL_REPORTED_BY_HARNESS`) |
| `cost` | obj | `claude_code_actual` (null), `currency` (`BRL`), `status` (`UNKNOWN`), `researcher_manual_funding_ceiling_brl` (70) |
| `limitations` | list[str] | Limitações declaradas |

### 1.10 `raw/fse1/reports/`

- `FSE1_REPORT.md`: relatório de geração (Markdown).
- `FSE1_INDEPENDENT_CHECK.json` (`fse1-independent-check-v1`): `format`, `generated_at_utc`,
  `run_root` (caminho absoluto), `freeze_sha256_retained`, `method`, `overall`
  (`PASS`/`PASS_WITH_NOTES`/`FAIL`), `checks` (lista; cada item `name`, `status`,
  `assertions_evaluated`, `anomaly_count`, `anomalies`, `notes`), `ledger_summary`.
- `orchestrator_rounds.log`: log textual das rodadas de geração (começa na rodada 4).

---

## 2. Manifestos — `manifest/`

### 2.1 `FSE0_FREEZE.json` e adendos (`fse-replay-freeze-anchor-v1`)

`FSE0_FREEZE.json` (freeze de geração), `FSE2_REPLAY_ADDENDUM.json` (V1, D-32, superado) e
`FSE2_REPLAY_ADDENDUM_V2.json` (V2, D-34, vigente para o replay) têm o mesmo formato. Cada um
tem um sidecar `.sha256` (`<hex64>  <nome>`). `FSE0_FREEZE_INVALID_EMPTY_SPECS.json` e
`FSE0_FREEZE_CANDIDATE_NOT_FROZEN.json` são versões rejeitadas/rascunho preservadas para
auditoria; não foram usadas.

| Campo | Tipo | Significado |
|---|---|---|
| `format`, `status` | str | `fse-replay-freeze-anchor-v1`, `FROZEN` |
| `run_id`, `freeze_id`, `commit`, `preparation_commit`, `frozen_at_utc` | str | Identidade e proveniência |
| `run_dir` | str | Caminho absoluto das trajetórias (proveniência) |
| `design_file_sha256` | hex64 | Hash de `configs/fse/design_100day_v1.json` |
| `trajectory_specs` | obj | `TID → spec_sha256` |
| `generation_artifact_sha256` | obj | Caminho relativo ao repositório → SHA-256 dos arquivos congelados da geração (50 arquivos) |
| `replay_contract.primary_window` | obj | `{"kind": "days", "value": 10}` |
| `replay_contract.anchor_lessons` | obj | `TID → lista de lições âncora` (todas as lições: 1..n_lessons) |
| `replay_contract.artifact_sha256` | obj | Caminho relativo → SHA-256 do código, configs e checkpoint P que o replay verifica antes de rodar |
| `replay_contract.paid.authorization_fingerprint` | hex64 | Fingerprint do registro de autorização |
| `replay_contract.paid.ledger_config_sha256` | hex64 | SHA-256 da configuração congelada do ledger (tabela `config`) |
| `replay_contract.paid.reservation_usd` | obj | Reserva por chamada: `typesafe_jev` `"0.002688"`, `openrouter_deepseek` `"0.22"` (adendos; no freeze original: `NOT_SELECTED`) |
| `replay_contract.paid.billing_upper_bounds.<rota>` | obj | `verified`, `input_tokens_max`, `output_tokens_max`, `input_usd_per_million`, `output_usd_per_million`, `fees_upper_usd`, `evidence` (texto) |
| `budget` | obj | `global_usd` `"4.00"`, `route_usd` por rota, `jev_smoke_unknown_reservation_usd` |
| `counts` | obj | `trajectories` 8, `lessons` 594, `outcomes` 4752 |
| `blockers`, `scope_note` | list[str], str | Notas declaradas |
| `amends`, `supersedes`, `addendum_created_at_utc`, `addendum_v2_created_at_utc` | obj/str | Só nos adendos: freeze emendado, campos alterados, decisão, versão superada |

### 2.2 `manifest/route_smoke/`

- `report.json` (`scope`, `results` por rota) e `window10_report.json` (`scope`,
  `lesson_count`, `results`): smokes pagos **sintéticos** do FSE-0 (sem dados de trajetória).
- `cache/{calls,requests,replies}/`: mesmo formato do cache do FSE-2 (§4.6). Os registros do smoke
  1 foram copiados para `raw/fse2/cache` e reutilizados nas âncoras da lição 1 (D-35).
- O ledger `budget.sqlite3` deste diretório foi realocado para `raw/fse2/ledgers/` (§4.9).

---

## 3. Configuração e código — `code/`

Arquivos relevantes para interpretar os dados: `code/configs/fse/design_100day_v1.json`
(desenho: `trajectories.<TID>.n_lessons`), `code/configs/fse/providers_v1.json` (rotas,
modelos, parâmetros e `public_facts` com as tarifas usadas nas estimativas do FSE-3),
`code/configs/fse/budget_policy_v1.json` (componentes do ledger; tetos zerados por política),
`code/configs/fse/budget_authorization_100day_v1.json` (autorização: `status`, `routes.<rota>.
ceiling_usd`, `data_governance`, `blk_1_decision`, `fingerprint`),
`code/runs/p-m2m3-final-v1/model.json` (checkpoint P),
`code/runs/fse-v1/benchmark/benchmark_p_b2.json` (benchmark de CPU local de `P_FULL` e `B2`) e
`code/GIT_PROVENANCE.json` (`git_available`, `head`, `branch`, `status_porcelain`,
`log_oneline_40`, `content_source`, `selection_pathspecs`, `self_files`,
`transitive_dependencies`).

---

## 4. FSE-2 — `raw/fse2/`

### 4.1 `predictions/<TID>/LNNN.json` — commit de predição

Envelope: `{"body": obj, "sha256": hex64}` (§0.3). Imutável; criado com criação exclusiva.

`body` (`format = fse-local-prediction-commit-v1`):

| Campo | Tipo | Significado |
|---|---|---|
| `format` | str | `fse-local-prediction-commit-v1` |
| `phase` | str | `PRIMARY_COMPLETE` (sete modelos). `PRIMARY` (só locais) existe no código para manifestos de teste; *não observado* |
| `trajectory_id` | str | TID |
| `prediction_lesson_index` | int | Lição predita (âncora) |
| `prediction_timestamp_seconds` | int | Instante de predição = `lesson_timestamp_s` da lição predita |
| `full_snapshot_id` | hex64 | Fingerprint do histórico público completo antes da âncora |
| `window` | obj | `{"kind": "days", "value": 10}` |
| `window_snapshot_id` | hex64 | Fingerprint do histórico após a janela (o que os modelos viram) |
| `window_member_event_ids` | list[str] | `event_id`s das exposições dentro da janela (vazia na lição 1) |
| `baseline_configuration` | obj | `prior` (prior congelado do P, `PI_TRAIN`), `frequency_strength` (5.0), `alpha_strength` (10.0) |
| `predictions` | obj | Um bloco por modelo (§4.2) |
| `paid_requests` | obj | `JEV_V2_1` e `DEEPSEEK_PROB` → bloco abaixo |
| `provenance` | obj | `freeze_sha256` (do adendo usado), `trajectory_seal_sha256` (bytes do `seal.json`), `trajectory_spec_sha256` |

`paid_requests.<modelo>`:

| Campo | Tipo | Significado |
|---|---|---|
| `request_key` | hex64 | Chave da chamada no cache e no ledger |
| `usage.input_tokens`, `usage.output_tokens` | int \| null | Tokens reportados pelo provedor |
| `usage.cost_usd` | float \| null | Custo **reportado pelo provedor** (OpenRouter `usage.cost`); Jev não reporta custo → `null` (desconhecido, nunca zero) |
| `transport_observation` | obj \| null | Medida do envio HTTPS desta execução: `http_status` (int), `wall_seconds` (float, s), `measurement` (`live_https_wall`). `null` quando a resposta veio do cache (por exemplo, âncoras da lição 1, D-35, e respostas Jev válidas reaproveitadas no reenvio D-38) |

### 4.2 Semântica das predições por modelo

Cada bloco cobre os 21 subjects elegíveis; somente os 4 subjects-alvo da lição são avaliados.

| Modelo | Onde está o escore | Semântica (`score_semantics` nas tabelas) | Probabilidade? | Métricas probabilísticas |
|---|---|---|---|---|
| `P_FULL` | `predictions.P_FULL.risk_by_subject` | `PROBABILITY`: P(erro) | Sim, se `status = OK` e `score_semantics = PROBABILITY` | Sim |
| `B0` | `predictions.B0` (`sid → float`) | `NULL_CONSTANT_TIE`: 0,0 para todos (empate total) | Não | Não |
| `B1` | `predictions.B1` | `PROBABILITY`: prevalência de Laplace da janela, igual para todos os subjects | Sim | Sim |
| `B2` | `predictions.B2` | `PROBABILITY`: frequência por subject encolhida à prevalência | Sim | Sim |
| `B3` | `predictions.B3` | `PROBABILITY`: frequência encolhida ao prior do P | Sim | Sim |
| `JEV_V2_1` | `predictions.JEV_V2_1` (valor `noul` da resposta Jev) | `ORDINAL`: escore ordinal em [0, 1]; maior = mais risco | **Não** | **Não** |
| `DEEPSEEK_PROB` | `predictions.DEEPSEEK_PROB` (`error_probability` da resposta) | `PROBABILITY`: P(erro) | Sim | Sim |

Bloco `predictions.P_FULL` (registro de predição do adaptador P):

| Campo | Tipo | Significado |
|---|---|---|
| `model_key` | str | `P` |
| `model_id` | str | `p-global-v1/m10-h1-c0.1` |
| `model_version` | hex64 | SHA-256 do checkpoint `model.json` |
| `adapter_config_fingerprint` | hex64 | Configuração do adaptador (atribuição `target-only-v2`) |
| `trajectory_id`, `day` | str, int | `day` = **índice da lição** predita (legado) |
| `snapshot_id` | hex64 | Igual a `window_snapshot_id` |
| `status` | str | `OK` (outros estados existem no contrato; *não observados*) |
| `score_semantics` | str | `PROBABILITY` |
| `eligible_subject_ids` | list[str] | 21 subjects |
| `ordered_subject_ids` | list[str] | Ranking: maior risco primeiro, desempate por id crescente |
| `raw_scores`, `risk_by_subject` | obj | `sid → float`; `risk_by_subject` é a probabilidade usada |
| `raw_response_sha256` | list | Vazio (modelo local) |
| `failure_detail` | str \| null | Detalhe de falha |
| `latency_ms` | float | Latência local da predição (ms); varia entre execuções |
| `usage` | obj | `category` (`COMPETITOR`), `component` (`P`), `cost_basis` (`MEASURED_RESOURCES_ONLY`), `requests` (0), `retries` (0), `primitive_evaluations` (21), `cpu_ms`, `wall_ms`, `phases_ms` (`end_to_end`, `feature_reconstruction`, `inference`, `preprocessing`, `ranking`, ms); `input_tokens`, `output_tokens`, `reasoning_tokens`, `cached_tokens`, `credits`, `cost_usd_observed`, `cost_usd_estimated`, `peak_memory_bytes` = `null` |

### 4.3 `predictions/commit_index.jsonl` — índice de commits (append-only)

Uma linha por tentativa de commit de uma unidade (âncora) por execução do driver, incluindo
falhas e reusos.

| Campo | Tipo | Significado |
|---|---|---|
| `event` | str | `commit` |
| `trajectory_id`, `lesson_index` | str, int | Unidade |
| `freeze_sha256`, `trajectory_seal_sha256` | hex64 | Âncoras usadas |
| `destination` | str | Caminho absoluto do commit (proveniência) |
| `transport` | str | `https` (`mock` existe para testes; *não observado*) |
| `started_utc`, `ended_utc` | str | Relógio de parede (UTC) |
| `wall_seconds` | float | Duração da unidade (s) |
| `attempts` | int | Tentativas internas da unidade |
| `attempt_errors` | list[str] | Mensagens de erro das tentativas (classe: mensagem), por exemplo `BudgetRefused`, `DuplicateRequestKey`, `ReplyRejected` |
| `status` | str | `COMMITTED` ou `FAILED` |
| `error` | str \| null | Erro final |
| `fatal` | bool | Só em `FAILED`: `true` interrompe novas unidades (ex.: recusa de orçamento) |
| `commit_sha256` | hex64 | Só em `COMMITTED`: digest do envelope; é o digest **retido** exigido pela avaliação |
| `destination_file_sha256` | hex64 | SHA-256 dos bytes do arquivo de commit |
| `commit_reused` | bool | `true` se o commit já existia (nenhuma chamada paga feita nesta execução) |
| `routes.<modelo>` | obj | `route`, `request_key`, `usage` (como §4.1), `from_cache` (`true`: servido do cache; `false`: envio HTTPS nesta execução; `null`: commit reutilizado ou indeterminado), `latency_seconds`, `http_status`, `latency_measurement` |

### 4.4 `evaluations/<TID>/LNNN.json` e `evaluations/evaluation_index.jsonl`

Envelope `{"format": "fse-replay-evaluation-v1", "body": obj, "sha256": hex64}` (§0.3),
escrito uma única vez.

| Campo de `body` | Tipo | Significado |
|---|---|---|
| `prediction_sha256` | hex64 | Digest retido do commit avaliado |
| `trajectory_id`, `lesson_index` | str, int | Âncora |
| `outcomes` | obj | `subject_id →` lista de `observed_y` (int ou null) das 2 exposições de cada subject-alvo |
| `concordance.<modelo>.credit` | float | Crédito: 1 por par comparável ordenado corretamente, 0,5 por empate de escore |
| `concordance.<modelo>.pairs` | int | Pares de subjects com taxas observadas diferentes (comparáveis) |
| `concordance.<modelo>.prediction_ties` | int | Pares comparáveis com escores iguais |
| `concordance.<modelo>.observed_ties` | int | Pares excluídos por taxas observadas iguais |
| `concordance.<modelo>.value` | float \| null | `credit / pairs`; `null` se `pairs = 0` |

Taxa observada de um subject = média de seus `observed_y` avaliáveis; subjects sem outcome
avaliável são excluídos.

`evaluation_index.jsonl` (uma linha por avaliação criada): `trajectory_id`, `lesson_index`,
`prediction_sha256`, `evaluation_sha256`, `file_sha256` (bytes do arquivo), `path` (caminho
absoluto), `at_utc`, `concordance.<modelo>` (`value`, `pairs`).

### 4.5 `tables/` — exportação plana do FSE-2

`predictions_long.csv` / `.jsonl`: uma linha por (âncora, modelo, subject elegível).

| Coluna | Tipo | Significado |
|---|---|---|
| `trajectory`, `cell`, `profile`, `calendar`, `replicate` | — | §0.4 (do `spec.json`) |
| `lesson_index`, `elapsed_day` | int | Âncora e seu dia de calendário |
| `model` | str | `P_FULL`, `B0`, `B1`, `B2`, `B3`, `JEV_V2_1`, `DEEPSEEK_PROB` |
| `subject_id` | str | Subject (21 por âncora e modelo, não só os alvos) |
| `score` | float | Escore de risco (§4.2) |
| `rank_within_anchor` | int | Rank de competição: 1 = maior escore; empates compartilham o melhor rank |
| `probability_or_null` | float \| vazio | Igual a `score` quando a semântica é `PROBABILITY`; vazio caso contrário |
| `is_probability_valid` | bool | `True` somente para semântica `PROBABILITY` |
| `score_semantics` | str | `PROBABILITY`, `NULL_CONSTANT_TIE`, `ORDINAL` |

`paid_calls.csv` / `.jsonl`: uma linha por (âncora, modelo pago).

| Coluna | Tipo | Significado |
|---|---|---|
| `trajectory`, `lesson` | str, int | Âncora (`lesson` = `lesson_index`) |
| `model`, `route` | str | `JEV_V2_1`/`typesafe_jev`, `DEEPSEEK_PROB`/`openrouter_deepseek` |
| `request_key` | hex64 | Chave da chamada |
| `input_tokens`, `output_tokens` | int | Do `usage` do commit |
| `reasoning_tokens`, `cached_input_tokens` | int \| vazio | Lidos do corpo da resposta no cache (DeepSeek: `completion_tokens_details.reasoning_tokens`, `prompt_tokens_details.cached_tokens`); vazio para Jev |
| `cost_usd_reported` | float \| vazio | Custo reportado pelo provedor; vazio para Jev |
| `from_cache` | bool \| vazio | Do primeiro commit não reutilizado no índice |
| `latency_seconds` | float \| vazio | `transport_observation.wall_seconds` |
| `http_status` | int | Status HTTP |
| `reply_sha256` | hex64 | Corpo da resposta no cache |

As versões `.jsonl` têm as mesmas chaves (valores JSON nativos; `null` em vez de vazio).

### 4.6 `cache/` — cache pago endereçado por conteúdo

- `calls/<request_key>.json`: registro da chamada (`fse-call-record-v1`).
- `requests/<body_sha256>.bin`: bytes exatos do corpo HTTP enviado (JSON). Sem cabeçalhos; nenhuma
  credencial.
- `replies/<reply_sha256>.bin`: bytes exatos da resposta do provedor. Respostas idênticas
  compartilham o mesmo arquivo.

Registro `calls/<request_key>.json`:

| Campo | Tipo | Significado / valores |
|---|---|---|
| `schema` | str | `fse-call-record-v1` |
| `request_key` | hex64 | §0.3 |
| `route` | str | `typesafe_jev`, `openrouter_deepseek` |
| `model` | str | `jev-1.14.0`, `deepseek/deepseek-v4.1-flash-1017` |
| `configuration_sha256` | hex64 | Fingerprint da configuração da rota |
| `body_sha256`, `body_bytes` | hex64, int | Corpo enviado |
| `measure` | obj | Jev: `body_bytes`, `state_bytes`, `largest_window_bytes`; DeepSeek: `body_bytes`, `prompt_bytes` |
| `state` | str | `OPEN` (marcador criado antes do envio), `RESPONDED` (resposta armazenada), `TRANSPORT_FAILED` (o transporte falhou; cobrança desconhecida). Observado: só `RESPONDED`. Um estado diferente de `RESPONDED` bloqueia o reenvio do request idêntico. |
| `http_status` | int | Status HTTP da resposta |
| `reply_sha256` | hex64 | Arquivo em `replies/` |
| `usage` | obj \| null | `input_tokens`, `output_tokens`, `cost_usd` (reportado; null se não reportado); `null` se a resposta não trouxe usage |
| `validation.verdict` | str | `VALID` ou `REJECTED` |
| `validation.reason` | str \| null | Motivo da rejeição. Observados: `HTTP_429` (arquivados em `cache_rejected/`), `CONTENT_COVERAGE` (HTTP 200 sem todos os subjects). Outros códigos possíveis no validador: `HTTP_<n>`, `MODEL_MISSING`, `MODEL_MISMATCH:*`, `PROVIDER_MISSING`, `PROVIDER_MISMATCH:*`, `USAGE_INVALID`, `ANSWERS_MISSING`, `COVERAGE`, `ANSWER_TYPE`, `NOUL_NOT_NUMBER`, `NOUL_OUT_OF_RANGE`, `CONTENT_*`, `CHOICES_MISSING`, `FINISH_REASON:*`, `BODY_ERROR`, `NOT_UTF8`, `NOT_AN_OBJECT`, `OVERSIZE_REPLY`, `DUPLICATE_KEY`, `NON_FINITE_*` |
| `error_class` | str \| null | Classe da exceção de transporte (só em `TRANSPORT_FAILED`) |

Corpo de request Jev (`requests/*.bin`, rota `typesafe_jev`): `model` (`jev-1.14.0`),
`questions` (`error_next__<sid>` → `type: "noul"`, `instructions`, `criteria.true`,
`criteria.false`), `state.history` (formato `fse-history-calendar-v2-legend`: `legend`
com a definição de cada campo, `lessons` da janela, `prediction_elapsed_day`,
`prediction_lesson_index`, `prediction_timestamp_seconds`, `subject_codes` `S01…S21 → sid`,
`secondary_tag_codes` `X… → tag`), `state.subject_glossary` (`sid → definição`).
Resposta Jev: `model`, `answers` (`error_next__<sid>` → `{type: "noul", noul: float ∈ [0,1]}`),
`usage` (`input_tokens`, `output_tokens`).

Corpo de request DeepSeek: `model`, `messages` (system + user, com o mesmo histórico e
glossário), `provider` (`order: ["deepinfra/fp8"]`, `allow_fallbacks: false`,
`require_parameters: true`, `data_collection: "deny"`, `zdr: true`), `reasoning.effort`
(`none`), `response_format` (`json_schema` estrito `subject_error_probabilities`), `max_tokens`
(4096), `temperature` (0), `top_p` (1), `seed` (1), `stream` (false), `usage.include` (true).
Resposta: formato chat completion do OpenRouter (`id`, `model`, `provider`, `choices[0].message.
content` = JSON `{"predictions": [{"subject_id", "error_probability"}]}`, `usage` com
`prompt_tokens`, `completion_tokens`, `cost`, `cost_details`, `prompt_tokens_details`,
`completion_tokens_details`).

### 4.7 `cache_rejected/pass<N>/`

Arquivamento do protocolo D-38: registros `REJECTED` com HTTP ≥ 400 e sem custo reportado, movidos
de `cache/calls` antes do reenvio.

- `calls/<request_key>.json`: o registro original (formato §4.6). Os corpos de request e resposta
  correspondentes continuam em `raw/fse2/cache/requests/` e `raw/fse2/cache/replies/`.
- `manifest.json` (UTF-8 com BOM): `pass` (int), `at_utc` (str), `archived` (lista de
  `{request_key, route, http, reason, reply_sha256}`), `retry_ledger` (caminho absoluto do ledger
  isolado da passagem), `decision` (`D-38`).
- `pass1`: 11 registros arquivados; o ledger `pass1.sqlite3` só contém o evento `open`
  (interrompido antes de qualquer chamada). `pass2`: `archived` vazio; reenvio realizado com
  `pass2.sqlite3`.

### 4.8 `logs/`

Saídas do driver: `commit_*.json`/`.err` (resumo JSON e stderr de cada lote; `.json` vazio quando
o lote foi interrompido), `retry_pass<N>.*`, `evaluate_*.*`, `export_*.*`, `analysis_smoke.*` e
`cache_seed_D35.json` (cópia verificada dos registros do smoke para o cache do FSE-2, D-35).
Resumo de commit: `units`, `committed_new`, `reused`, `failed`, `not_started`,
`stopped_on_refusal`, `stop_reason`, `failures`. Valores informativos; os índices JSONL são a
fonte autoritativa.

### 4.9 `ledgers/` — ledgers de orçamento

`raw/fse2/ledgers/budget.sqlite3` (ledger principal: smokes do FSE-0 e replay),
`pass1.sqlite3`, `pass2.sqlite3` (ledgers isolados de reenvio, D-38): cópias byte a byte. Para
cada um, `raw/fse2/ledgers/<nome>/schema.sql` e um CSV por tabela (`config.csv`, `events.csv`,
`reservations.csv`), exportados com o banco aberto em modo somente leitura. **O gasto total do
replay é a soma do ledger principal com os ledgers de reenvio.**

Valores monetários: strings decimais com 9 casas (`"0.220000000"`), aritmética exata em
nano-USD (`*_nano` = USD × 10⁹).

Tabela `config` (uma linha, `id = 1`), `value` = JSON canônico: `ledger_version`
(`fse-budget-ledger-v1`), `policy_fingerprint`, `authorization_fingerprint`,
`component_caps_nano` (`DEEPSEEK`, `JEV`: 2.000.000.000; `SUBSCRIPTION_HAIKU`: 0),
`global_cap_nano` (4.000.000.000), `route_refusals`. O SHA-256 desse texto é o
`ledger_config_sha256` do freeze.

Tabela `events` (append-only por triggers; encadeada por hash):

| Coluna | Tipo | Significado |
|---|---|---|
| `id` | int | 1, 2, … |
| `prev_hash`, `row_hash` | hex64 | Cadeia (§0.3) |
| `at_utc` | str | Relógio de parede (segundos) |
| `kind` | str | Ver abaixo |
| `route` | str \| null | `typesafe_jev`, `openrouter_deepseek` (`haiku_subagent_subscription` existe; *não observado*) |
| `component` | str \| null | `JEV`, `DEEPSEEK` (`SUBSCRIPTION_HAIKU` *não observado*) |
| `request_key` | hex64 \| null | Chamada |
| `run_id` | str | `fse-100d-r2-v1` |
| `status` | str \| null | Estado resultante: `RESERVED`, `SETTLED`, `UNKNOWN_COST`, `REFUSED` (observados); `RELEASED`, `NO_API_CHARGE` (*não observados*) |
| `reserved_usd` | str \| null | Valor reservado (ou, em `estimate_reconcile`, o novo valor estimado) |
| `settled_usd` | str \| null | Custo liquidado |
| `detail` | str (JSON) | Detalhe por tipo (abaixo) |

Tipos de evento (`kind`):

| `kind` | `status` | Significado | `detail` |
|---|---|---|---|
| `open` | null | Criação do ledger com a configuração congelada | Igual ao `config` |
| `reserve` | `RESERVED` | Reserva atômica antes de um envio | `meta`, `requested_nano` |
| `refused` | `REFUSED` | Reserva recusada (nada enviado) | `meta`, `requested_nano`, `reason`, `message`. `reason` ∈ `DUPLICATE_REQUEST_KEY`, `NO_AUTHORIZATION`, `ROUTE_NOT_AUTHORIZED`, `OVERRUN_HALT`, `ORPHANED_OPEN_RESERVATION`, `COMPONENT_CAP`, `GLOBAL_CAP` (observados: `DUPLICATE_REQUEST_KEY`, `COMPONENT_CAP`) |
| `settle` | `SETTLED` ou `UNKNOWN_COST` | Fechamento após a resposta. `SETTLED` quando há custo observado válido (≤ 9 casas); senão `UNKNOWN_COST`, mantendo a reserva inteira como valor em risco | `overrun`, `usage` (`input_tokens`, `output_tokens`, `cost_usd`) |
| `reconcile` | `SETTLED` (ou `UNKNOWN_COST`/`RELEASED` por decisão) | (a) D-36: liquida um `UNKNOWN_COST` com o custo **reportado pelo provedor** arredondado para cima a 10⁻⁹ USD (`reconcile_unknown_observed`); (b) resolução de reserva órfã com decisão registrada | (a) `evidence`, `overrun`, `usage`; (b) `decision` ∈ `SETTLE_OBSERVED`, `SETTLE_UNKNOWN`, `RELEASE_NO_CHARGE`, `evidence` |
| `estimate_reconcile` | `UNKNOWN_COST` | Substitui a reserva em risco por uma **estimativa tarifária** autorizada; status continua `UNKNOWN_COST` e não há fatura (smoke Jev; respostas 429 da D-37, US$ 0,001) | `evidence`, `previous_reservation_usd`, `classification` = `TARIFF_ESTIMATE_NOT_INVOICE` |
| `release` | `RELEASED` | Liberação com evidência de que nada chegou ao provedor (*não observado*) | `evidence` |
| `subscription_usage` | `NO_API_CHARGE` | Uso da rota por assinatura Haiku (*não observado*; a geração não registrou eventos no ledger) | `harness_reported_tokens`, `token_status`, `meta` |

Tabela `reservations` (projeção mutável dos eventos; uma linha por `request_key`):

| Coluna | Tipo | Significado |
|---|---|---|
| `request_key` | hex64 | Chave primária |
| `route`, `component`, `run_id` | str | Como em `events` |
| `reserved_nano`, `reserved_usd` | int, str | Reserva vigente (após `estimate_reconcile`, o valor estimado) |
| `status` | str | `RESERVED` (aberta), `SETTLED`, `UNKNOWN_COST`, `RELEASED` |
| `settled_nano`, `settled_usd` | int, str \| null | Preenchidos se e somente se `status = SETTLED` |
| `usage_json` | str \| null | Usage canônico registrado no fechamento |
| `opened_event_id`, `closed_event_id` | int | Eventos de abertura e do último fechamento/reconciliação |

Valor comprometido contra os tetos: `RESERVED` e `UNKNOWN_COST` contam `reserved_nano`; `SETTLED`
conta `settled_nano`; `RELEASED` conta 0.

---

## 5. FSE-3 — `processed/fse3/`

Saída de `scripts/fse_analysis.py`. As colunas abaixo vêm do código de
`src/buildarticle/fse/analysis/` e foram conferidas no cabeçalho de uma execução smoke parcial
(excluída do bundle); os valores finais não foram inspecionados para esta documentação.

### 5.1 `results.json` (`schema = fse3-analysis-results-v1`)

| Chave | Conteúdo |
|---|---|
| `schema`, `scope_notes` | Esquema e notas de escopo (endpoint, intervalos, métricas permitidas, naturezas de custo) |
| `design` | `trajectories_found`, `design_complete_eight_trajectories`, `expected_lessons` (por TID), `expected_lessons_source` (`design_json`/`observed`), `committed_lessons`, `expected_anchors`, `committed_anchors`, `exposures`, `common_lesson_index_support` (S, menor número de lições entre trajetórias) |
| `outcomes` | `divergence` (linha `all` de `divergence_summary`), `qa` (arquivos de lição/estado lidos, divergências entre traço privado e registro, `latent_available`), `target_gap_check` (`exposures`, `target_gap_mismatches`) |
| `analysis_A` | `prediction_source` (`predictions_long.csv` ou `commit_json`), `models_present`, `models_absent`, `common_intersection_anchors`, `common_intersection_coverage`, `per_model` (linhas de `performance_models`), `evaluate_primary_crosscheck` (`documents`, `model_lessons_compared`, `not_comparable`, `mismatches`, `first_mismatches`) |
| `analysis_B` | `primary_spec` (`calendar_days<=100`), `primary`, `primary_report` (`family`, `bootstrap_seed`, `bootstrap_replicates`, `interval_note`, `significance_claimed = false`, `contrasts`), `specs`, `by_spec` |
| `analysis_C` | `config` (regra C4 congelada), `verdicts`, `support`, `latent_descriptive` |
| `analysis_D` | `rates_usd_per_mtok` (tarifas congeladas por modelo pago), `paid_calls` (QA de leitura), `summary`, `local`, `pareto_fronts` |
| `analysis_E` | `figure_backend` (`png` com matplotlib, senão `svg`), `figures` (por figura: `figure`, `status` `DRAWN`/`NOT_DRAWN`, `reason`, `files`, `notes`) |
| `qa.predictions` | QA de leitura: `replay_json` (commits lidos, fases, duplicatas, avaliações), `predictions_csv`, `csv_vs_commits` (`common_keys`, `only_csv`, `only_commits`, `score_mismatches`, `probability_mismatches`), `source`, `index` |
| `outputs` | Caminho relativo → SHA-256 de cada arquivo escrito (exceto `results.json`) |
| `analysis_manifest` | `git_head` (null fora de um repositório git), `code_sha256` (hash dos módulos de análise), `python`, `bootstrap` (`replicates` 10.000 por padrão, `seed`, `seed_derivation`), `input_roots` (**caminhos absolutos** dos diretórios de entrada), `inputs` (lista de `root`, `path`, `sha256`, `bytes`), `inputs_digest` |

### 5.2 Tabelas (`processed/fse3/tables/`)

Vocabulário comum: `model` ∈ {`P_FULL`, `B0`, `B1`, `B2`, `B3`, `JEV_V2_1`, `DEEPSEEK_PROB`};
`population` ∈ {`common_intersection` (âncoras válidas para todos os modelos; população
primária), `own_coverage` (âncoras válidas do próprio modelo)}; `axis` ∈ {`calendar_days`,
`lesson_index`}; `spec` = rótulo do marco (`<axis><=M`, cumulativo) ou do bloco
(`<axis> in [lo,hi]`, fechado); `kind` ∈ {`cumulative`, `block`}; `level` ∈ {`trajectory`, `cell`,
`profile`, `calendar`, `macro`, `micro`}. Concordância = `credit / pairs` (§4.4); "macro" = média
de peso igual das quatro células (cada célula = média das réplicas); "micro" = pares agregados.

| Arquivo | Uma linha por | Colunas |
|---|---|---|
| `outcomes_long.csv` | Exposição (4.752) | `trajectory`, `cell`, `profile`, `calendar`, `replicate`, `lesson_index`, `elapsed_day`, `position`, `subject`, `intended_y`, `observed_y`, `observed_status`, `divergence`, `target_gap`, `usage_gap` |
| `divergence_summary.csv` | Grupo (`level` ∈ `trajectory`, `cell`, `profile`, `calendar`, `all`) | `level`, `group`, `lessons`, `exposures`, `divergent`, `divergence_rate`, `intended_correct_observed_incorrect`, `intended_incorrect_observed_correct`, `not_assessable`, `intended_error_rate`, `observed_error_rate`, `assessable` |
| `anchor_coverage.csv` | Modelo × âncora esperada | `model`, `trajectory`, `lesson_index`, `status` (`VALID`, `MISSING`, `INCOMPLETE`, `INVALID_SCORE`, `INVALID_PROBABILITY`, `NO_OUTCOMES`), `in_common_intersection` |
| `performance_models.csv` | Modelo × população | `model`, `population`, `expected_anchors`, `valid_anchors_model`, `anchors_evaluated`, `coverage_model`, `coverage_evaluated`, `failures_missing`, `failures_incomplete`, `failures_invalid_score`, `failures_invalid_probability`, `no_outcomes`, `probabilistic_model`, `status` (`EVALUATED`/`NO_ANCHORS`), `macro_day100`, `micro_day100`, `design_complete`, `comparable_pairs`, `credit`, `prediction_ties`, `observed_ties`, `lessons_without_pairs`, `auc_within_day`, `auc_pairs`, `kendall_tau_b_mean`, `spearman_rho_mean`, `rank_corr_days_used`, `precision_at_k_mean`, `recall_at_k_mean`, `at_k_k`, `at_k_days_used`, `probabilistic_status` (`EVALUABLE`/`NOT_APPLICABLE`), `log_loss` (probabilidades recortadas em [10⁻⁶, 1−10⁻⁶]), `brier`, `ece` (10 bins de largura igual), `n_probabilistic_outcomes`, `log_loss_epsilon` |
| `concordance_by_lesson.csv` | Modelo × âncora válida | `model`, `trajectory`, `lesson_index`, `elapsed_day`, `n_observed_subjects`, `credit`, `pairs`, `prediction_ties`, `observed_ties`, `value`, `in_common_intersection` |
| `calibration_bins.csv` | Modelo probabilístico × população × bin | `model`, `population`, `bin` (0–9), `lower`, `upper`, `count`, `mean_p`, `observed_rate` |
| `milestone_specs.csv` | Especificação de marco/bloco | `axis`, `spec`, `kind`, `status` (`SUPPORTED`, `NOT_SUPPORTED_BEYOND_COMMON_LESSON_SUPPORT`), `common_lesson_support`, `primary` |
| `longitudinal_groups.csv` | Modelo × spec × nível × grupo | `model`, `axis`, `spec`, `kind`, `level`, `group`, `value`, `credit`, `pairs`, `lessons`, `lessons_with_pairs`, `supported_replicas`, `complete`, `pooled_value` (= `credit/pairs` do grupo) |
| `paired_contrasts.csv` | Contraste × spec | `axis`, `spec`, `kind`, `name` (`P_minus_B2`, `P_minus_DEEPSEEK_PROB`, `P_minus_JEV_V2_1` — família primária no marco de 100 dias — e `P_minus_B3`, exploratório), `minuend`, `subtrahend`, `primary`, `status` (`EVALUABLE`/`NOT_EVALUABLE`), `reason`, `estimate`, `ci_low`, `ci_high`, `interval_level` (0,95; rótulo do código, ver nota abaixo), `bootstrap_replicates`, `inference_status` (`NOT_EVALUABLE` se o contraste não é avaliável; senão `NOT_EVALUABLE_NULL_SYMMETRY_UNESTABLISHED`, pois a simetria não é assumida; `EXACT_SIGN_FLIP_ASSUMPTION_DECLARED` existe no código e não é usado), `p_two_sided` (vazio: nenhum p-valor é calculado) |
| `paired_trajectory_differences.csv` | Contraste × spec × trajetória | `name`, `axis`, `spec`, `trajectory`, `minuend_value`, `subtrahend_value`, `difference` |
| `cumulative_by_elapsed_day.csv`, `cumulative_by_lesson_index.csv` | Modelo × marco inteiro 1..100 (dias) ou 1..S (lições) | `model`, `axis`, `milestone`, `macro`, `micro`, `pairs` |
| `c4_verdicts.csv` | Execução C4 × fonte | `run` (`daily_H50` = aplicação primária D-07, `daily_H100`, `irregular_all`, `daily_H50_R<r>`, `irregular_all_R<r>`), `scope`, `source` (`observed`/`intended`), `horizon_lessons`, `verdict` (`MET`, `NOT_MET`, `INCONCLUSIVE`, `NOT_EVALUABLE`), `branch`, `interaction_I`, `f_a`, `f_d`, `stratified_interaction`, `support_ok` |
| `c4_support.csv` | Execução × fonte × perfil | `run`, `source`, `profile`, `short_outcomes` (lacuna 1–3 dias), `long_outcomes` (≥ 4 dias), `first_outcomes`, `short_rate`, `long_rate`, `f` (= `long_rate − short_rate`), `min_outcomes_required` (60), `sufficient` |
| `c4_latent.csv` | Execução | `run`, `status` (`DESCRIPTIVE`/`NOT_AVAILABLE`), `f_a_latent`, `f_d_latent`, `interaction_latent`, `short_count_A`, `long_count_A`, `short_count_D`, `long_count_D` (erro latente `1 − p_correct`; descritivo, sem regra de veredito) |
| `retention_gap_bins.csv` | Escopo × grupo × bin de lacuna | `scope` (`trajectory`, `cell`, `profile`, `calendar`, `calendar_replicate`, `profile_replicate`), `group`, `gap_bin` (`first`, `1`, `2-3`, `4-7`, `8+`, `short_1_3`, `long_4plus`, `all`; sobre `target_gap`), `attempts`, `assessable`, `errors`, `observed_error_rate`, `intended_error_rate`, `latent_error_rate`, `latent_count`, `intended_observed_disagreements` |
| `economics_calls.csv` | Chamada paga (linha de `paid_calls`) | `model`, `route`, `trajectory`, `lesson_index`, `elapsed_day`, `request_key`, `duplicate_request_key` (a mesma chave já apareceu: não é cobrada de novo), `input_tokens`, `output_tokens`, `reasoning_tokens`, `cache_tokens`, `cost_observed_usd`, `cost_estimated_usd`, `cost_nature` (§6), `from_cache`, `latency_s`, `http_status`, `source` (`paid_calls.csv`/`commit`) |
| `economics_summary.csv` | Modelo pago | `model`, `calls_total`, `calls_unique`, `duplicate_request_keys`, `from_cache_true`, `from_cache_unknown`, `effective_lessons` (âncoras válidas), `calls`, `estimated_usd`, `estimated_unknown_calls`, `observed_usd`, `observed_unknown_calls`, `estimated_usd_per_call`, `observed_usd_per_call`, `observed_usd_per_effective_lesson`, `estimated_usd_per_effective_lesson`, `observed_cost_nature`, `estimated_cost_nature`, `input_tokens_sum`, `input_tokens_mean`, `output_tokens_sum`, `output_tokens_mean`, `reasoning_tokens_sum`, `cache_tokens_sum`, `latency_n`, `latency_mean_s`, `latency_median_s`, `latency_p95_s`, `latency_max_s`, `throughput_calls_per_s`, `http_non_200`, e colunas por marco `estimated_usd__<tag>`, `observed_usd__<tag>`, `estimated_usd_per_call__<tag>` com `<tag>` ∈ `day_le_50`, `day_le_100`, `day_1_50`, `day_51_100`. Um total que contém custo desconhecido é vazio, e a contagem de desconhecidos vai ao lado. |
| `economics_milestones.csv` | Modelo pago × spec de calendário | `model`, `axis`, `spec`, `kind`, `calls`, `estimated_usd`, `estimated_unknown_calls`, `observed_usd`, `observed_unknown_calls`, `estimated_usd_per_call`, `observed_usd_per_call`, `input_tokens_sum`, `input_tokens_mean`, `output_tokens_sum`, `output_tokens_mean` |
| `economics_context_growth.csv` | Modelo pago × `lesson_index` | `model`, `lesson_index`, `calls`, `input_tokens_mean`, `output_tokens_mean`, `estimated_usd_per_call`, `observed_usd_per_call` |
| `economics_local.csv` | Modelo local | `model`, `source` (`benchmark_json`/`none`), `cost_nature`, `cost_unit` (`cpu_seconds`), `cost_usd` (sempre vazio), `cpu_seconds_per_prediction_median`, `cpu_seconds_per_prediction_mean`, `wall_seconds_per_prediction_median`, `per_call_latency_median_s`, `per_call_latency_p95_s`, `throughput_predictions_per_s_median`, `inrun_calls`, `inrun_wall_median_s`, `inrun_wall_p95_s`, `inrun_cpu_median_s` (tempos do P medidos durante o replay), `note` |
| `pareto_points.csv` | Frente × modelo | `front` (`concordance_vs_api_usd_estimated_per_inference`, `concordance_vs_api_usd_observed_per_inference`, `concordance_vs_local_cpu_seconds_per_prediction`, `concordance_vs_median_latency_s`, `log_loss_vs_api_usd_estimated_per_inference`, `brier_vs_api_usd_estimated_per_inference`), `model`, `x`, `x_unit` (`usd`, `cpu_seconds`, `seconds`), `x_nature` (§6), `y`, `y_metric` (`macro_concordance_day100`, `log_loss`, `brier`), `on_front`, `dominated_by` (lista separada por `;`), `excluded_reason` |
| `input_manifest.csv` | Arquivo de entrada lido | `root` (`trajectories`, `replay`, `design`, `providers`, `benchmark`), `path` (relativo à raiz rotulada), `sha256`, `bytes` |

**Nota sobre `paired_contrasts.csv` → `interval_level = 0.95`.** O valor 0,95 é o rótulo que o
código grava, não uma cobertura obtida. O bootstrap reamostra blocos de réplica, e o desenho tem só
2 blocos (`R1`, `R2`). Com 2 blocos, o intervalo `[ci_low, ci_high]` é exatamente
`[min(R1, R2), max(R1, R2)]` da diferença por réplica: a amplitude entre as duas réplicas. Não tem
cobertura de 95% nem interpretação inferencial; é descritivo (D-40; Auditoria D).

### 5.3 Figuras (`processed/fse3/figures/`)

`figNN_<slug>.png` ou `.svg` (backend em `results.json`), sempre acompanhada de
`figNN_<slug>.csv` com os pontos plotados (`figure`, `series`, `x`, `x_label`, `y`). Figura sem
nenhum ponto finito não é desenhada: em seu lugar há `figNN_<slug>.note.txt` com o motivo.
Figuras: 01 `concordance_by_milestone`, 02 `cumulative_concordance_by_day`, 03
`paired_differences_by_day`, 04 `cells_day100`, 05 `cumulative_concordance_by_lesson_index`, 06
`error_by_target_gap`, 07 `context_tokens_by_lesson`, 08 `marginal_cost_by_lesson`, 09
`latency`, 10 `calibration` (só modelos probabilísticos), 11
`pareto_concordance_vs_api_usd_estimated_per_inference`, 12
`pareto_concordance_vs_median_latency_s`.

---

## 6. Natureza dos custos

Custos de naturezas diferentes nunca são somados entre si.

| Rótulo / fonte | Natureza | Onde aparece |
|---|---|---|
| `OBSERVED_PROVIDER_REPORTED` | Custo **reportado pelo provedor** na resposta (OpenRouter `usage.cost`). Não é fatura. | `cost_observed_usd`, `observed_*` (FSE-3); `usage.cost_usd` (commits, cache); `cost_usd_reported` (FSE-2); ledger `SETTLED` |
| D-36 (`reconcile`) | Custo reportado pelo provedor arredondado **para cima** a 10⁻⁹ USD, porque o ledger congelado só aceita 9 casas | Ledger: `kind = reconcile`, `status = SETTLED` |
| `ESTIMATED_TOKENS_X_FROZEN_RATES` | **Estimativa tarifária**: tokens × tarifas públicas congeladas em `configs/fse/providers_v1.json` (`public_facts`: Jev US$ 0,042/M de entrada, saída gratuita; DeepSeek US$ 0,098/M entrada e US$ 0,294/M saída, tarifa promocional registrada). Tokens de raciocínio assumidos dentro da saída; tokens em cache sem desconto. | `cost_estimated_usd`, `estimated_*` (FSE-3) |
| `TARIFF_ESTIMATE_NOT_INVOICE` | Estimativa tarifária autorizada registrada no ledger no lugar da reserva em risco; o status continua `UNKNOWN_COST` | Ledger: `kind = estimate_reconcile` |
| `UNKNOWN_COST` (ledger) / `UNKNOWN` (FSE-3) | Custo desconhecido: nunca zero. No ledger, a reserva (ou a estimativa) permanece como valor em risco contra os tetos | Jev (não reporta custo); falhas sem usage |
| Reserva (`reservation_usd`) | Limite superior conservador por chamada, derivado de limites e tarifas de lista publicados (Jev 64.000 tokens × US$ 0,042/M = US$ 0,002688; DeepSeek (1.048.576 × 0,20 + 4.096 × 0,60)/10⁶ + 0,005 ≤ US$ 0,22). Não é custo. | Freeze/adendos; ledger `reserve` |
| `LOCAL_COMPUTE_ESTIMATE` | Segundos de CPU por predição medidos no benchmark local; **nunca convertidos em USD** | `economics_local.csv`, frente `..._local_cpu_seconds_...` |
| `MEASURED_RESOURCES_ONLY` | Recursos medidos do P durante o replay (`cpu_ms`, `wall_ms`, `phases_ms`), sem custo monetário | `predictions.P_FULL.usage.cost_basis` |
| `NO_API_CALL_LOCAL_COMPUTE_EXCLUDED` | Modelos locais posicionados em 0 USD de API nas frentes de Pareto em USD; computação local excluída desse eixo | `pareto_points.csv` `x_nature` |
| `LOCAL_BENCHMARK_MEDIAN_WALL`, `LIVE_HTTPS_MEDIAN_WALL` | Latência: mediana local de benchmark vs mediana do tempo de parede HTTPS ao vivo | `pareto_points.csv` `x_nature` |
| Haiku (simulador) | Assinatura Claude Code; custo monetário individual **UNKNOWN** (não reportado; não é zero); fora do ledger | `HANDOFF_FSE1.json` → `cost` |

---

## 7. Arquivos de nível de bundle

### 7.1 `ARTIFACT_INDEX.json` (`fse-final-audit-bundle-v1`)

| Chave | Conteúdo |
|---|---|
| `format`, `bundle` | Formato e nome do ZIP |
| `member_count`, `total_bytes_indexed`, `category_counts` | Totais; categorias `raw`, `processed`, `operational`, `documentation`, `audit`, `historical`, `code` |
| `purpose_table` | Regras `pattern` (regex) → `category`, `purpose`; a primeira que casa vence |
| `members[]` | `path`, `category`, `purpose`, `size`, `sha256`, `source` (rótulo portátil `handoff:`, `repo:`, `fse_root:`, `generated:…`), `relations` (ids de grupos). Índice e somas têm `size`/`sha256` nulos e `integrity` explicativo |
| `relations_note`, `relation_groups` | Grupos `trajectory/<TID>` (`spec`, `seal`, `attempts`, `lessons`), `lesson/<TID>/L<NNN>` (`lesson`, `simulator_request`, `simulator_response`, `latent_state`, `prediction_commit`, `evaluation`, `paid_calls`), `call/<raiz>/<request_key>` (`call_record`, `request_body`, `reply_body`) |
| `exclusions[]` | `source`, `reason` e, em exclusões agregadas, `file_count`, `bytes` |
| `relocations[]` | `source`, `member`, `reason` |
| `missing_sources[]` | `key`, `source`, `required` |
| `placeholder_documents`, `notes` | Documentos substituídos por placeholder (deve ser vazio) e notas do build |

### 7.2 `SHA256SUMS.txt`

Uma linha por membro, exceto ele próprio: `<hex64><dois espaços><caminho>` em ASCII, ordem
lexicográfica, `\n`.

### 7.3 `BUNDLE_BUILD_REPORT.json` (fora do ZIP)

`format` (`fse-final-audit-bundle-v1-build-report`), `bundle`, `member_count`,
`total_uncompressed_bytes`, `zip_bytes`, `zip_sha256`, `per_prefix` (`members`, `bytes` por
prefixo), `secret_scan` (`PASS`), `verified`, `exclusions`, `missing_sources`, `allowed_missing`,
`placeholder_documents`, `notes`.

### 7.4 `historical/EXTERNAL_REFERENCES.json`

`note` e `references[]`: `name`, `location` (rótulo portátil), `role`, `embedded` (`false`),
`size`, `sha256` (ou `present: false`), `sidecar_member`, `sidecar_matches`.

---

## 8. Campos e valores não observados

Existem no código, mas não ocorreram nos dados inspecionados (2026-12-01): `observed_status =
NOT_ASSESSABLE` / `observed_y = null`; tentativas de renderização além da primeira (arquivos
`_a<N>`) e eventos `response_rejected`, `transport_failure`, `halted`; `phase = PRIMARY`;
`P_FULL.status ≠ OK`; estados de chamada `OPEN` e `TRANSPORT_FAILED`; eventos de ledger `release`
e `subscription_usage` e estados `RELEASED`/`NO_API_CHARGE`; recusas `NO_AUTHORIZATION`,
`ROUTE_NOT_AUTHORIZED`, `OVERRUN_HALT`, `ORPHANED_OPEN_RESERVATION`, `GLOBAL_CAP`; transporte
`mock`. As tabelas e figuras finais de `processed/fse3/` não foram inspecionadas (só o código e o
cabeçalho de uma execução smoke parcial).
