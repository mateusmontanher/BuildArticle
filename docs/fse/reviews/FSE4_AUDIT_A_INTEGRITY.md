# FSE-4 — Auditoria A: integridade científica

- Data: 2026-12-01
- Auditor: Agente de auditoria A (independente das implementações revisadas; somente leitura, exceto este arquivo)
- Run: `fse-100d-r2-v1`. Raiz de evidências: `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\`
- Branch `fse-v1`, HEAD `22eeaea`
- Scripts descartáveis do auditor: `C:\Users\leand\AppData\Local\Temp\claude\143cdfa121a75b16\47298c27-3ec9-4dac-8558-7e52a017a32d\scratchpad\audit_a\` (`timing.py`, `spot.py`, `targetonly.py`, `retries.py`, `diff_manifests.py`, `check_hashes.py`, `cand.py`, `div.py`, `dupkeys.py`, `cfg.py`)
- Todos os horários estão em UTC. Os commits git estão em −03:00 e foram convertidos.

## Veredito: **PASS** (com ressalvas MINOR, sobretudo documentais)

Não encontrei vazamento causal, violação de target-only, assimetria de informação entre modelos, reenvio motivado por outcome nem mudança de janela, âncoras, prompts ou modelos depois de observar resultados. Não há achado CRITICAL nem MAJOR.

Há desvios de processo que precisam ser declarados antes do bundle final:

- olhada interina em resultados parciais;
- replay iniciado antes do gate FSE-1;
- hash do freeze só entrou no git depois do início da geração;
- hashes obsoletos no freeze;
- documentação incompleta ou desatualizada.

Nenhum desses desvios altera dados ou predições.

## Linha do tempo verificada (UTC)

| Evento | Instante | Evidência |
|---|---|---|
| Candidato do freeze commitado (janela, âncoras e specs idênticos ao freeze) | 02:35:49 | commit `57e6201`; `cand.py` |
| D-25..D-27 (desenho reduzido, janela de 10 dias) | 02:34:29 | commit `f79d1b0` |
| Commit do freeze | 07:41:27 | `5a10f97` |
| `FSE0_FREEZE.json` (sha `051ac023…ff02`) | mtime 07:42:31; `frozen_at_utc` 07:41:45.88 | `manifest\` |
| Primeiro request de geração / primeira lição | 14:50:09.65 / 14:51:03 | `generation\A1-R1\requests\d001_request.json`, `lessons\d001.json` |
| Primeira menção ao sha do freeze no git | 15:14:52 | `33f5173` (com D-31..D-33) |
| Adendo V1 (`b7385372…`) | 15:14:38 | `FSE2_REPLAY_ADDENDUM.json` |
| Seals A2-R1 / D2-R1 | 15:56:59 / 15:57:04 | `seal.json` |
| Adendo V2 (`247fba69…`) e D-34 | 15:58:48 / 15:58:58 | manifesto; `d1bd92d` |
| Primeira linha do `commit_index` (FAILED, chave duplicada) | 15:59:06.949 | `fse2\predictions\commit_index.jsonl` |
| Primeira predição comprometida (A2-R1 L001) | 16:00:13 | `fse2\predictions\A2-R1\L001.json` |
| D-35/D-36 | 16:02:34 | `e7ea3d5` |
| D-37 / D-38 | 16:12:22 / 16:20:49 | `5192fd8` / `0b577e8` (último commit que altera `src/`) |
| Primeira avaliação (irregulares) e smoke de análise parcial | 16:21:14 / 16:22:26 | `evaluation_index.jsonl`; `fse3_smoke_partial\results.json` |
| Seals das trajetórias diárias | 16:41:16–16:41:26 | `seal.json` |
| Revisão independente do gate FSE-1 | 16:46:14 | `FSE1_INDEPENDENT_CHECK.json` |
| Fim dos commits diários; reenvios D-39 (passagem 3) | 17:00:24; 17:23:06 | `logs\commit_daily_pass1.*`, `retry_pass3.*` |
| D-39 registrado | 17:22:56 (arquivo) / 17:23:55 (commit) | `DECISION_LOG.md`; `22eeaea` |
| Avaliação final e análise | 17:26:00 / 17:26:21 | `evaluation_index.jsonl`; `fse3\results.json` |

## Verificações realizadas

### 1. Freeze prospectivo — PASS (ver A-1 e A-2)

**Hashes.** Recomputei os SHA-256 de `FSE0_FREEZE.json`, `FSE2_REPLAY_ADDENDUM.json` e `FSE2_REPLAY_ADDENDUM_V2.json`. Conferem com os sidecars e com D-31, D-32 e D-34.

**Ordem temporal.** O freeze foi gravado às 07:42:31. O primeiro request de geração saiu às 14:50:09, cerca de 7 h depois. Os adendos V1 (15:14:38) e V2 (15:58:48) antecedem a primeira linha do `commit_index` (15:59:06) e a primeira predição (16:00:13). As 971 linhas do `commit_index` citam `freeze_sha256 = 247fba69…`.

**Diff freeze → V1.** Mudam só `paid.billing_upper_bounds`, `paid.reservation_usd`, `freeze_id`, `scope_note`, `blockers` e metadados `amends`. Janela, âncoras, specs e artefatos ficam inalterados.

**Diff V1 → V2.** Mudam só os hashes de `ledger/ledger.py` (`64067923…` → `acb1b58f…`) e de `replay/paid_ledger.py` (`defaf8cc…` → `5ea65ca0…`), mais metadados (`supersedes`, `freeze_id`, timestamp). Confirmei que os hashes antigos são os blobs de `f79d1b0` e os novos são os blobs de `5a10f97` e de HEAD.

**Artefatos congelados.** Os 50 de geração e os 21 de replay do V2 conferem com o disco atual. O conteúdo é igual a `5a10f97` e a HEAD; sete arquivos diferem apenas por CRLF (ver A-9). As 8 `spec_sha256` conferem.

**Janela, âncoras e modelos.** Janela `{"kind":"days","value":10}`. Âncoras 100/100/45/52 × 2 (todas as lições). Há uma única configuração por rota nas 1.170 chamadas do cache:

- DeepSeek: `deepseek/deepseek-v4.1-flash-1017`, config `94dfd804…`;
- Jev: `jev-1.14.0`, config `14c88c08…`.

Nenhum arquivo em `src/` mudou depois de `0b577e8` (16:20:49), portanto antes da primeira avaliação. O código de análise (`src/buildarticle/fse/analysis`) não muda desde `33f5173` (15:14:52), antes de qualquer predição.

### 2. Causalidade e ausência de vazamento — PASS

**Código.**

- `sealed.py:110-127`: o prefixo usa apenas `records[: lesson_index - 1]`.
- `window.py:70` e `window.py:80-81`: só entram lições com dia < D e ≥ D−10.
- `local.py:40-92`: recusa eventos com `day >= as_of_day` ou `t >= prediction_t`.
- `payload.py:94-99` e `payload.py:200-205`: filtro de chaves proibidas; eventos no instante da predição ou depois são recusados.

**Spot-check de 19 âncoras e 38 corpos de request** (14 aleatórias com seed 20261201, mais A1-R1 L100, D2-R2 L52, A2-R1 L2, D1-R2 L45 e A1-R1 L18), comparados aos arquivos de lição. Resultado: **0 problemas substantivos.**

- O `body_sha256` do corpo confere com o registro da chamada.
- `prediction_lesson_index` e `prediction_elapsed_day` são os da âncora.
- Todas as lições do payload têm índice < âncora e `elapsed_day` ∈ [D−10, D−1]. O conjunto bate exatamente com o recomputado a partir dos arquivos de lição.
- Target, outcome (= `observed_y`), timestamp e co-tags conferem evento a evento.
- Nenhum evento da lição-âncora aparece.
- Não há strings de TID, perfil, célula, `intended_y`, divergência ou maestria nos corpos.

O script também acusou `state`, `seed`, `response_format` e `require_parameters`. São falsos positivos: campos do envelope das APIs Jev e OpenRouter, fora do payload de histórico.

**Commit antes da avaliação.**

- Cada trajetória foi selada antes da sua primeira tentativa de replay (8/8). A menor folga é A2-R2: 23 s.
- As 594 avaliações ocorreram depois do commit correspondente (0 violações, tanto por `at_utc` quanto por mtime).
- `prediction_sha256` = `commit_sha256` em 594/594.
- Nenhuma âncora tem mais de um `commit_sha256` distinto.

### 3. Target-only — PASS

- **Payloads.** Cada evento tem exatamente as chaves `timestamp_seconds`, `target`, `outcome`, `duration_seconds` e `secondary_tags`. As co-tags são só códigos, sem outcome (38 corpos verificados).
- **Estados do simulador.** Em 594/594 transições `state_d(k−1)` → `state_dk`, só mudam entradas dos sujeitos-alvo da lição k (0 violações; `targetonly.py`). Isso confirma, de forma independente, a verificação 6 de `FSE1_GATE_REVIEW.md`.

### 4. Paridade de informação — PASS

O mesmo `policy` (`contract["primary_window"]`) alimenta tanto `window_snapshot` → `build_payload` (LLMs) quanto `prepare_anchored_predictions` (P e B0–B3) (`workflow.py:221-257`).

Nas 19 âncoras amostradas, o conjunto de lições e o número de eventos do payload LLM coincidem com `window_member_event_ids` do P. `P_FULL.snapshot_id == window_snapshot_id`.

Exemplo, D1-R2 L45: `window={"kind":"days","value":10}`, `full_snapshot_id=60ddc77c…`, `window_snapshot_id=97bf8001…`, 80 eventos (lições 35–44).

### 5. Desenho reduzido — PASS

- D-25 (E excluído, r=2, 100 dias, marcos 50/100) foi commitado em `f79d1b0` às 02:34:29, antes do freeze.
- Irregulares com 45 e 52 lições e último dia 100. Recomputei com `calendars.irregular_elapsed_days`: as próximas lições cairiam nos dias 101/103 (R1) e 101/102 (R2). O dia 100 é natural, não forçado, e não houve extensão.
- D-33 (ablação retirada) foi commitado às 15:14:52, antes da primeira predição (16:00:13). O freeze nunca continha ablação.

### 6. Decisões em tempo de execução D-35..D-39 — PASS (ver A-4)

**D-35.** As 8 âncoras L001 usam as mesmas chaves: Jev `6776f40a…` e DeepSeek `582bab0d…`. Os registros de chamada em `fse2\cache` são byte-idênticos aos do smoke, e as respostas são idênticas. Os corpos `c4c9848c…` e `b832cbda…` estão presentes. O histórico de L1 é vazio (0 eventos).

**D-36.** O diff de `runner.py` entre `33f5173` e `0b577e8` só contém conciliação de custo (`reconcile_reported_cost`). Não toca predição nem seleção.

**D-37/D-38/D-39.** Comparei os 13 registros rejeitados arquivados com os registros aceitos da mesma chave: `body_sha256`, `configuration_sha256` e modelo são **idênticos** em 13/13.

| Passagem | Registros | Motivo da rejeição | Resultado |
|---|---|---|---|
| pass1 | 11 | HTTP 429 `HTTP_429` | reenvio aceito: HTTP 200 VALID |
| pass3 | 2 | HTTP 200 com `CONTENT_COVERAGE` | reenvio aceito: HTTP 200 VALID |

Distribuição das falhas no `commit_index`:

- 17× `ReplyRejected: HTTP_429` (o mesmo request falha de novo em várias passagens, sem novo envio);
- 4× `BudgetRefused: COMPONENT_CAP`;
- 2× `CONTENT_COVERAGE`;
- 1× `DuplicateRequestKey`.

Nenhum gatilho depende de valor de predição ou de outcome. O runner não reenvia `ReplyRejected` automaticamente (`runner.py:145-151`).

### 7. Limites das conclusões — PARCIAL (ver A-5 e A-6)

- `FINAL_SCIENTIFIC_REPORT.md` ainda não existe, e `docs/fse/final/README.md` tem placeholders. Por isso não pude auditar as conclusões comparativas.
- O README mantém linguagem descritiva: "intervalos … apenas descritivos (duas réplicas; nenhum p-valor)" (`README.md:108-109`).
- `STATUS.md` está desatualizado. Ele subdeclara o andamento; não há afirmação exagerada.
- `FSE1_REPORT.md` contém uma afirmação mecanística sem suporte (A-6).

### 8. Divergência intended → observed — PASS

Recomputei nos traces privados: 127 casos `intended=erro → observed=correto`, 0 no sentido oposto, de 1.013 erros pretendidos.

- Os payloads usam `observed_y` (spot-check).
- A avaliação usa `observed_y` (`workflow.py:330-333`).
- As 594 lições foram aceitas na 1ª tentativa, sem reamostragem (`FSE1_GATE_REVIEW.md` §7).
- A divergência está declarada em `FSE1_REPORT.md` e na nota N1 da revisão do gate.

## Achados

**A-1 MINOR — Hash do freeze sem âncora git anterior à geração.**

- A primeira menção a `051ac023…` no git é `33f5173`, às 15:14:52, cerca de 25 min depois do primeiro request de geração (14:50:09). Antes disso, a anterioridade do freeze só é provada pelo mtime (07:42:31), que não é à prova de adulteração.
- `frozen_at_utc` (07:41:45.88) foi herdado da montagem inválida `FSE0_FREEZE_INVALID_EMPTY_SPECS.json` (mtime 07:41:45.91). O arquivo válido foi gravado 46 s depois.
- Mitigação verificada: o candidato commitado em `57e6201` (02:35:49) tem janela, âncoras, `trajectory_specs`, `design_file_sha256` e os 21 hashes de replay idênticos ao freeze. O conteúdo científico estava, portanto, ancorado no git cerca de 12 h antes da geração.
- Recomendação: declarar isso na seção Methods/Provenance.

**A-2 MINOR — Freeze com hashes obsoletos (D-34).**

- O freeze ligou `ledger.py` e `paid_ledger.py` às versões de `f79d1b0`, não às de `5a10f97`. Verifiquei os blobs. A verificação pré-freeze não pegou o erro; o gate fail-closed pegou.
- O V2 foi criado 18 s antes do primeiro commit de replay. O código executado é o de `5a10f97` e de HEAD.
- Sem impacto científico: só código de ledger e custo. O defeito de processo deve constar nas limitações.

**A-3 MINOR — Replay, avaliação e olhada interina antes de completar e validar FSE-1.**

O replay das irregulares começou às 15:59 com a geração diária ainda em curso (até 16:41). Em seguida:

- as avaliações das irregulares (16:21) e o smoke de análise parcial `fse3_smoke_partial` (16:22) foram produzidos antes de qualquer commit diário (16:41–17:00);
- tudo isso ocorreu antes da revisão independente do gate FSE-1 (16:46);
- a especificação diz que o replay só ocorre "após receber e validar FSE-1" (`NOTION_FSE_REVISED_SNAPSHOT.md:90`).

Mitigações verificadas:

- cada trajetória foi selada e verificada pelo engine antes do seu replay;
- o gate deu PASS_WITH_NOTES, sem anomalias;
- nenhum `src/` mudou depois de 16:20:49;
- 594/594 lições foram aceitas na 1ª tentativa;
- a geração é guiada por intenções congeladas.

O DECISION_LOG não declara a olhada interina. `fse3_smoke_partial/` é excluído do bundle como "superado" (`README.md:242`). Recomendação: registrar como desvio no DECISION_LOG e incluir no bundle o smoke parcial, ou ao menos seu hash e horário.

**A-4 MINOR — D-39 decidido depois da olhada interina.**

- O registro (17:22–17:23) é posterior a 16:22. O gatilho foi só de schema (HTTP 200, 1 de 21 subjects), e o reenvio foi byte-idêntico.
- Afeta 2 de 594 âncoras. A alternativa (âncora ausente para todos os modelos) também independe de outcome.
- D-37(3) já previa prospectivamente, às 16:12, a recuperação de unidades rejeitadas, mas só para HTTP 429.
- Aceitável; recomendo declarar o timing.

**A-5 MINOR — Documentação incompleta ou desatualizada.**

- `final/README.md:96-98` e `README.md:295` citam D-35..D-38 e omitem D-39.
- `README.md:131` lista os ledgers `budget`, `pass1` e `pass2` e omite `pass3.sqlite3`.
- `STATUS.md` parou às 07:42 e ainda declara FSE-1..FSE-4 "NÃO INICIADA".
- `FINAL_SCIENTIFIC_REPORT.md` não existe.

**A-6 MINOR — Afirmação sem suporte em `FSE1_REPORT.md`.**

- O relatório diz: "o renderizador Haiku tende a produzir respostas corretas quando instruído a errar em itens fáceis".
- O `p_correct` médio dos erros pretendidos renderizados como corretos é 0,643 (mediana 0,664, n=127). Nos renderizados como erro, é 0,617 (mediana 0,634, n=886). A diferença é pequena e não houve teste.
- Recomendação: reformular como hipótese.

**A-7 INFO — Predições compartilhadas por input idêntico.**

- Além de L001 (D-35, predição obtida no smoke pré-freeze, às 02:32), há mais dois pares de chave idêntica: A2-R1 e D2-R1 nas lições 29 e 45.
- A causa são janelas vazias: há 12 âncoras com janela vazia (8 L001 e 4 irregulares com lacuna > 10 dias).
- Input público idêntico produz resposta idêntica, e isso vale também para P e baselines. Recomendo declarar.

**A-8 INFO — Isolamento por código, não por processo.**

`sealed_public_prefix` carrega todos os registros, inclusive os futuros (`sealed.py:101`), e fatia o prefixo (`sealed.py:125`). Os preditores só recebem o snapshot ou payload janelado, o que é correto. A garantia depende do código congelado.

**A-9 INFO — Hashes congelados sobre bytes CRLF.**

Sete arquivos congelados estão em CRLF na árvore de trabalho e diferem do blob git só por fim de linha. Reproduzir a partir de um clone limpo exige `core.autocrlf` equivalente. `REPRODUCTION_GUIDE.md` deve dizer isso.

**A-10 INFO — Script de smoke não rastreado.**

`scripts/fse_window10_smoke.py` não está rastreado. Ele gerou o smoke de janela 10 (02:46), cujas respostas não entram em resultados: as chaves `34ff…` e `7f06…` não aparecem em produção.

## Não verificado

- Recomputação dos valores de maestria do simulador.
- Identidade efetiva do Haiku.
- Custos e faturas (escopo da auditoria C).
- Métricas FSE-3 (escopo da auditoria B). Só observei que `fse3_independent\compare.txt` reporta concordância.
- Conclusões do relatório final, que ainda não existe.
