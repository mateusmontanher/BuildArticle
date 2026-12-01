# FSE-0.0 — Relatório de inspeção (read-only)

Data: 2026-11-30. Três agentes read-only (sem escrita, sem chamadas de API, sem segredos impressos):
(1) simulador, tempo, motor e agenda; (2) adaptadores, serialização, ledger e contexto; (3) estatística,
hashes, freeze e testes-base. Verificação direta adicional pelo integrador: legenda do DeepSeek (N7),
timestamp do LP (`longitudinal/contracts.py:52-96`), meia-vida de P (`model.json`, `"h": 1`).

## 1. Simulador, tempo, motor e agenda

**Existe e funciona**
- `calendar_v2.py:16-32`: LessonTime (lesson_index, elapsed_day, timestamp). usage_gap e target_gap são
  calculados por `pre_lesson_gaps` (`:67-131`), não armazenados. Usage gap é diferença de dias decorridos;
  target gap conta desde a última exposição avaliável (não avaliáveis não reiniciam). Dias podem pular;
  índices de lição não (`:53-64`). Serialização (`contracts.py:323-379`) e selagem
  (`trajectory_manifest_v2.py:64-65`) são conscientes de dias decorridos.
- Pausas não geram eventos no caminho selado: eventos vêm dos planos (`engine.py:497-499`); selagem exige
  contagem exata por lição (`trajectory_manifest_v2.py:76-79`).
- Simulador é consciente de dias decorridos (`simulator/lesson.py:152-158, 167, 196`; `simulator/state.py:275-278, 336-367`).
- Maestria inicial e meia-vida por subject: semente (seed, trajectory, subject) (`state.py:232-244`).
  subject_sd_logit: A 0,7 (`profiles_v2.json:54`), D 0,8 (`:103`).
- Carregador de perfis estrito (`simulator/profiles.py:188-205, 375-397`); aceita só versões LP e exige A e D.
- Correção é autoridade do código (`correction.py:152-179`); estado usa desfechos corrigidos (`external.py:251-265`).
- Agenda pareada: sem repetição na lição (`agenda_v2.py:109-114`), sem reuso global (`:95, 119`),
  A e D compartilham slots (`:131-135`). Hash e fingerprint do banco verificados no carregamento
  (`staple.py:255-276`).

**Faltante ou defeituoso para o FSE**
1. O motor não tem dia decorrido: o tempo do evento é o índice da lição (`engine.py:359`); a requisição
   omite elapsed_day (`:440-448`); o armazenamento limita eventos pelo índice (`history.py:282-283`).
   Testes fixam o relógio diário (`tests/longitudinal/test_w6_engine.py:131`).
2. `calendar_v2` não é usado pelo motor nem pelo armazenamento; o CLI de replay constrói LessonTime diário
   (`scripts/lp_run.py:359`).
3. Duzentas lições falham: `lesson_id` recusa dia > 50 (`contracts.py:56, 84-85`); a agenda tem padrão de
   50 lições (`agenda_v2.py:25, 94`).
4. Perfil E não é expressável (versões, pareamento e chaves fixos; `profiles.py:29-36, 188-195`).
5. Não há cliente direto da API Anthropic em `src/` ou `scripts/`. Não é necessário: o Haiku usa subagentes
   (D-01).
6. `managed_transport_v2.py:56-125` não está conectado para LP2 e fixa a tentativa 1 antes da chamada
   (`:60-64`). Não reutilizar.
7. Amostragem descarta o registro de reuso (`agenda_v2.py:158-159`).

**Pontos de extensão propostos (não aplicados em código congelado)**
- Criar `calendar_clock` em módulo novo; sem editar `engine.py`, `history.py`, `contracts.py` do LP.
- Motor FSE em pacote próprio, reutilizando somente funções puras; teste de equivalência no caso diário
  contra o motor LP.

**Contagens verificadas**
- Banco `runs/longitudinal-pilot-v1/bank/eligible_bank.jsonl`: 4.981 exercícios com IDs únicos, 21 subjects,
  0 sem tag, 4.782 com 2 ou mais tags (18.129 associações, média 3,64).
- Exercícios por subject: menor = formulaic (92); maior = subject_pronouns (2.935).
- Demanda: 1.600 sorteios por 200 lições. Simulação a 200 lições (seed 20261201): 1.594 distintos, 3 reusos
  (todos formulaic), 0 duplicatas na lição.

**Riscos de integridade**
1. Pausas não podem ser expressas; mudança parcial passaria despercebida.
2. Correção executada duas vezes sem checagem de igualdade (`external.py:251-265` vs `engine.py:451-460`).
3. Guarda de vazamento (`state.py:375-391`) sem chamador em produção.
4. Padrão LP1 (`lesson.py:215, 230-231`) deixa exposição não avaliável reiniciar o esquecimento
   (`state.py:329`); FSE usa target-only-v2.
5. Chaves de traço incluem a letra do perfil (`state.py:237, 241`); FSE usa (réplica, perfil, subject).
6. Gerenciador de execução: `complete=True` autoafirmado (`managed_transport_v2.py:86`).
7. `pre_lesson_gaps` confia em dias de lições anteriores (`calendar_v2.py:102-117`).
8. Divergência de status: `profiles_v2.json:3` diz PROPOSED_NOT_FROZEN; `correction.py:7` diz PROPOSED.

## 2. Adaptadores, serialização, ledger e contexto

**Existe e funciona (lido; testes não executados por este agente)**
- Carregador de P verifica o hash do checkpoint e a identidade (`adapters/p_adapter.py:77-82, 150-153, 184-187`).
  Hash do `runs/p-m2m3-final-v1/model.json` = `9ed355c3…cd19`. Sem adaptação online (`p_adapter.py:417`).
  Evento na instância de previsão ou depois gera erro (`p_adapter.py:216-221`).
- Guardas causais: `contracts.py:227-228, 340-341`; `history_windows.py:80-93`; `replay_coordinator_v2.py:58-75`;
  `replay_evidence_v2.py:37-39`.
- Jev reserva antes de cada envio (`jev_adapter.py:718-729`), mantém a reserva total com cobrança desconhecida
  (`786-790`), faz parse estrito e checa o modelo ecoado (`542-576, 806-814`).
- LLM reserva por tentativa, liquida e grava requisições e respostas de forma única (`llm_v2.py:796-800, 824, 868-871, 1094-1117`).
- Ledger SQLite V2: `BEGIN IMMEDIATE`, timeout 30 s, `synchronous=FULL` (`longitudinal/ledger_v2.py:94-98`);
  uma transação checa cap de componente, cap global e estouro antes do insert (`:189-205`); liquidação
  idempotente (`:251-252`). Testes com processos reais: 8 processos disputando 0,3 com cap 1,0, 3 vencem
  (`tests/longitudinal/test_ledger_v2.py:36-58`); 6 processos com a mesma chave, 1 vence (`:61-76`).

**Faltante ou defeituoso para o FSE**
1. Sem cache de conteúdo nem idempotência: chaves Jev e LLM usam uuid4 por chamada (`jev_adapter.py:715-717`;
   `llm_v2.py:806, 819-822`). O executor LP pula registros OK (`engine.py:749-759, 780-793`);
   `replay_coordinator_v2.py:86-91` não pula e pode cobrar de novo.
2. Legenda do Jev desligada por padrão (`jev_adapter.py:159-160`); o freeze V2 usou calendário sem legenda
   (`scripts/lp2_freeze.py:126`).
3. **Legenda do DeepSeek ausente (N7).** `llm_v2.py:494-498`; `_calendar_prompt` sem codificação de desfecho
   (`:157-163`); o prompt cita a legenda (`qwen_adapter.py:76-78`), mas o payload emite `null` (`contracts.py:358`).
   Teste de calendário LLM compara só paridade com Qwen (`tests/longitudinal/test_llm_v2.py:136-148`).
4. Autorização é string não vazia, não registro (`jev_adapter.py:822-828`). `HttpJevTransport.send` checa só a
   chave (`:470-473`), então envio direto contorna o gate. OpenRouter usa booleano padrão False
   (`qwen_adapter.py:454, 466-471`). O ledger não tem campo de autorização.
5. Modelo e rota servidos não são verificados nem registrados para LLM (`llm_v2.py:949-951, 965-966`).
6. Sem política de contexto nem medição em 50/100/150/200. Janelas existem (`history_windows.py:66-157`),
   mas só são aplicadas quando o chamador passa tamanho (`replay_v2.py:57`; `replay_coordinator_v2.py:37, 88-91`).
7. **DeepSeek registrado como Qwen:** `model_key "QWEN"` (`lp2_llm_config.json:17`), componente `QWEN`
   (`llm_v2.py:125`), cap `QWEN` 2,2 (`budget_lpr_v2.json:4-6`).
8. Sem estado "desconhecido": custo desconhecido é booked como ESTIMATED no reserve integral
   (`ledger.py:95-100`; `llm_v2.py:1065-1073`; `jev_adapter.py:786-790`). Reservas não carregam `meta`
   (`ledger_v2.py:176`; `jev_adapter.py:720`; `llm_v2.py:824`).
9. Append-only por convenção apenas: reservas são atualizadas no lugar (`ledger_v2.py:259, 279`).

**Fatos verificados**
- **Meia-vida de P = 1 dia.** `runs/p-m2m3-final-v1/model.json:5` tem `"h": 1`. E* = 1 − 2^(−Δt/h), Δt em dias
  desde a última exposição (`src/buildarticle/data/c2/features.py:28-36`; `data/c2/engine.py:131-135`).
  Teste afirma E* = 0,5 em Δt = 1 dia (`tests/longitudinal/test_lpr_history_windows.py:89, 102-105`).
  Docs que dizem 7 dias estão errados: `profiles_v2.json:11`, `lp2_freeze_v2.json:465`,
  `lp2_freeze_v2_1_jev.json:485` (ver `docs/fse/ERRATA_v1.md`, E-01).
- **Legenda do Jev.** Texto em `jev_adapter.py:247-257` (1 = ERRO, 0 = CORRETO, null = não avaliável).
  Direção coincide com `contracts.py:206`. Inserida em `state.history.legend` só com as duas flags ligadas
  (`jev_adapter.py:272-273`). O payload V2 não tinha legenda (`tests/longitudinal/test_lpr_qa_regressions.py:158`).
  O teste existente (`test_lpr_qa_regressions.py:138-160`) verifica só a subcadeia "1 = ERROR", então
  passaria mesmo com a codificação invertida. Nenhuma checagem automática de inversão existe;
  `MockJevTransport` ignora a legenda (`jev_adapter.py:410-427`).
- **Requisição Jev:** POST para `api.typesafe.ai`, caminho `/v1/systemone`, chave `JEV_API_KEY`
  (`jev_adapter.py:76-77, 474-485`). Modelo `jev-1.14.0` (`:78`). Corpo `{model, state:{history, subject_glossary},
  questions}` (`:261-314`). Resposta `{model, answers:{noul∈[0,1]}, usage}` (`:530-576`). Padrões: ordinal,
  uma requisição, zero retentativas (`:164, 166-168`).
- **Rota DeepSeek** (`lp2_llm_config.json`): modelo `deepseek/deepseek-v4.1-flash-1017` (`:16`); provedor
  `deepinfra/fp8` (`:23-28`); `allow_fallbacks` false (`:2`); `require_parameters` true (`:32`);
  `data_collection` deny (`:7`); ZDR true (`:41`); temperatura 0,0 (`:38`); seed 1 (`:35`); raciocínio none
  (`:29`); max_tokens 4096 (`:15`); PROBABILITY com json_schema estrito (`:19`; `llm_v2.py:534-541`).
  Preço de entrada 0,098 e de saída 0,294 USD/Mtok; tetos 0,2 e 0,6 (`:8-9, 21-22`). Sem fonte no repositório.
  Custo lido de `usage.cost` observado (`llm_v2.py:1033, 1059`). Até 3 tentativas (`:14`).
  Endpoint `openrouter.ai/api/v1/chat/completions`, chave `OPENROUTER_API_KEY` (`qwen_adapter.py:65-66`).
- **Ledger V2:** `config(id=1, caps JSON em nano-USD)` (`ledger_v2.py:73-76`); `reservations(key PK, component,
  reserved, status reserved|settled|released, charged, usage_fp)` (`:77-81`); `events` (`:82-86`);
  `run_configurations` (`:124-127`). Orçamento: global 3,0; JEV 0,8; QWEN 2,2 (`budget_lpr_v2.json:3-7`).
- **Serialização calendar-v2:** `serialize_history_calendar_v2` (`contracts.py:323-379`) emite lesson_index,
  elapsed_day, timestamp_seconds, duration_seconds, target, outcome (0, 1 ou null), secondary_tags e campos
  de instante de previsão; sem legenda. Tamanho em bytes = `len(serialize(prefix).encode("utf-8"))`.
- **Causalidade:** nenhum caminho entrega desfecho da lição corrente nem estado privado a competidor
  (`replay_v2.py:57-64`; `replay_coordinator_v2.py:58-75`).

**Riscos de integridade**
- Custo subregistrado sem bloco de uso (`llm_v2.py:1015-1020`; teste `test_llm_v2.py:284`); token ausente
  leva o pior caso (`:1042-1043`).
- Reserva omite bytes do schema (`llm_v2.py:800`, via `qwen_adapter.py:355-357`).
- Bytes gravados diferem dos enviados: canonical JSON gravado (`llm_v2.py:550, 798`; `contracts.py:36-40`), mas o
  transporte envia `json.dumps` padrão (`qwen_adapter.py:479`).
- Jev "nunca lança" é falso: erro na liquidação após chamada paga deixa reserva aberta (`jev_adapter.py:719-723, 841-845`).
- Cada tentativa é nova cobrança (`llm_v2.py:873-876`).
- Checagem de rota falha aberta quando `provider` é ausente (`llm_v2.py:950`). ZDR é declaração (`budget_lpr_v2.json:8`).
- Durabilidade no Windows: sem fsync de diretório (`durability_v2.py:11-12`).
- Leitura sem limite na OpenRouter (`qwen_adapter.py:489`); Jev limita 256 KiB (`jev_adapter.py:487, 544-545`).
- Atribuição padrão do P = `lp1` (`p_adapter.py:209-210, 373`), que dá a competidores exposições de co-tag que
  eles nunca recebem; LP2 fixou `target-only-v2` (`scripts/lp2_freeze.py:148`).
- `JsonlBudgetLedger` só tem lock de thread (`ledger.py:6-7`); não usar no FSE.
- `LlmAdapterConfig` usa Qwen por padrão (`llm_v2.py:176-180`); `JevConfig` usa histórico compacto (`jev_adapter.py:159`).

## 3. Estatística, freeze, hashes e testes-base

**Hashes (computados)** — SHA-256 de arquivo:
- `data/manifests/lp1_freeze_v1.json` = `62ff7dd2ac7e02d332efdf693469ed5cfa95e5eba2a3a6cae0d182ac88ec9554`
- `data/manifests/lp2_freeze_v2.json` = `b59e6ff7e3d7aea10a0c2d95abe94de3b74a792e037fba90714c56997a514d17` (confere com o registro)
- `data/manifests/lp2_freeze_v2_1_jev.json` = `e6e7997b01ec382ee073cb8260d613f67d998399c06be9cd013f6d494ee53f19` (confere)
- `data/reports/LONGITUDINAL_COMPARISON_PILOT_AUDIT_BUNDLE.zip` = `50ea97925e7367e44bc261c2e26ead18506f798c550075f29c22d7166895772e` (confere)
- `data/reports/LONGITUDINAL_COMPARISON_PILOT_V2_AUDIT_BUNDLE.zip` = `ce1b7aec7629867d36c75595610d28cf598c3f08b9f19993ca16206631b9b595` (confere)
- Checkpoint P `runs/p-m2m3-final-v1/model.json` = `9ed355c359c9f63c6ef9fd23ca3b195529f78ae10de50cd083ec87a29852cd19`; igual a `model_sha256` nos três freezes e em `p_adapter.py:82`.
- Fingerprints recomputados pela regra canônica do repositório: LP1 `70e7c740adef8dd4e91434f0687b56c7d4b1dfa7a6cc2da47cf4061c36741b8d`; V2 `9f10fbab588c54b5f3f540b6c677814e147fa54c3e5ce0d07fcda38461d32c73`; V2.1 `7e7ea153b1bc72a072e257fe037ba9bdf4d229f86b6e0722de497f1ed76f41f2`.
- Hashes sem referência gravada: `configs/p_experimental_v1.json` (`a3661062…8efc`), `configs/p_training_v1.json` (`fc684dd1…30a4`), `configs/default.toml` (`f1d2695f9d541d97ba65ef41e80a170f87c3bc8c35dc77beb2dbc3d57b3d63bb`), `data/manifests/c1_contract_v1.json` (`b3e39852b0c634ade97d558dfb4259d3f0458a0eea1f4a3b5fed03ceeb217647`).

**Parâmetros de freeze (valores literais)**
- LP1: `lp1-freeze-v1`, `FROZEN_BEFORE_L4`, commit `65c7abc42c5b62a1dd7c5479966655776f0ca5bd`, semente 20261130.
- LP2 V2: `FROZEN`, `lp2-freeze-v2`, commit `cf0ce6e64384c0b985d190b56df9107e134344a1`, fingerprint `9f10fbab…c73`.
- V2.1 (`post_hoc: true`, só Jev): commit `930388198e1d4f8de79f51a488f882627a8a5f25`, fingerprint `7e7ea153…1f2`.
- Baselines: B0 empate (0,5 esperado); B1 = (E+1)/(N+2) no prefixo de alvo; B2 = (e_s + k·B1)/(n_s + k), k = 5,0,
  partida fria B1; B3 = (e_s + m·prior)/(n_s + m), m = 10,0, prior = 0,08538176827714611.
- Custos: Jev 42 nano-USD por token de entrada; LLM 0,098 e 0,294 USD/Mtok (`usage.cost` observado); P estimado a partir
  de USD 0,08925/h para 2 vCPU ("não reverificado"); assinatura do simulador, cobrança de API nula.
  Tetos LP2: Jev 0,8; QWEN 2,2; global 3,0 USD.
- C4-V2: I = F_D − F_A; F = erro(gap ≥ 4) − erro(gap 1–3); ≥ 60 avaliáveis por célula; MET se I ≥ 0,05, F_D ≥ 0,03 e
  I estratificado > 0; NOT_MET se I < 0 ou F_D ≤ 0; NOT_EVALUABLE se célula curta; senão INCONCLUSIVE.
  Bootstrap por cluster de subject, 2000 réplicas, semente 20261201.
- Agenda LP2: `lp-agenda-v2-paired`, semente 20261201, réplica 1, `schedule_sha256 a52b8ce0…d20`, calendário diário, 50 lições.
- P: `p-global-v1/m10-h1-c0.1`; m = 10,0; h = 1,0; C = 0,1; features [alpha, e_star, v, t].

**Implementações de métricas e marcos**
- Concordância com empate: `evaluation_v2.py:40-69` (empates observados pulados; empates de previsão = 0,5).
- AUC dentro do dia: `scientific_v2.py:258-298`. Spearman e Kendall tau-b: `:301-331, 334-354`; média diária
  `:357-397`. Precision e recall@K: `:400-458`. Log loss com clip 1e-6: `:41, 479-482`. Brier: `:530`.
  Calibração e ECE (10 bins): `:485-523`. Não probabilísticos devolvem NOT_APPLICABLE (`:466-476`).
- Bootstrap pareado com blocos de trajetória ou réplica: **inexistente** no código congelado.
- C4: `c4_diagnostics_v2.py:67-108`; `c4_report` (`:138-188`) fixa o veredito em NOT_ASSESSED. A lógica real está em
  `scripts/lp2_analysis.py:326-335`, sem teste. Saída LP2: INCONCLUSIVE, I = 0,01936, F_A = 0,05576, F_D = 0,07511.
- Marcos 50/100/150/200: só funções de índice em `fse/contracts.py`; nenhuma métrica agregada em marco.

**Economia e Pareto**
- Custo por chamada: `llm_v2.py:340, 626`; `qwen_adapter.py:210`; estimadores `jev_adapter.py:915`, `qwen_adapter.py:1093`.
- Custo de infraestrutura de P: `ledger.py:698-749`, com duas bases de preço conflitantes (ver ERRATA E-03).
- Latência: LP2 reporta média, p50 e máximo (`lp2_analysis.py:153-155`); p95 só no LP1 (`lp_analysis.py:197`).
  Vazão: inexistente. Custo por trajetória: só LP1 (`lp_analysis.py:230`). Pareto: inexistente.

**Execução de testes-base**
- `.venv\Scripts\python.exe -m pytest tests/longitudinal -q -p no:cacheprovider`: **468 passed, 0 failed,
  0 skipped, 0 errors**, 49,18 s. Suplementar `tests/fse`: 15 passed (antes de 16 com a semente bootstrap).

**Artefatos congelados e testes-guarda**
- Testes guarda: `test_w3_p_adapter.py:360-361, 404-405`; `p_adapter.py:179-188`; `test_lpr_qa_regressions.py:158`;
  `test_w7_aggregation.py:236`.
- Sem teste automático: hashes de freeze e bundle, fingerprints, `schedule_sha256`, veredito C4, saídas de `lp2_analysis`.
- Risco: `lp2_analysis --out` sobrescreve `metrics.json` e `c4_v2.json`.

**Lacunas**
- Não há pipeline de avaliação FSE; `fse/` tinha só contratos (antes desta fase).
- Escala: LP2 = 2 trajetórias × 50 lições; FSE = 18 × 200. Perfil E ausente. Calendário irregular implementado mas não executado.
- Faltam: inferência pareada, agregação por marco, Pareto, vazão, p95 do LP2, runner de benchmark do P, testes do veredito C4.
- `evaluation.py:601-602` desempata precision@K por ID do subject (proibido pela regra V2). Usar `scientific_v2`.
- `configs/default.toml` tem padrões de P (m 5, meia-vida 7) diferentes do P congelado (m 10, h 1, C 0,1).
