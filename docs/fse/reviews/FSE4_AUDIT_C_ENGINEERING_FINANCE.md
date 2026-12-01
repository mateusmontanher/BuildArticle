# FSE-4 — Auditoria C: integridade de engenharia e financeira

- Auditor: Agente de Auditoria C (independente das implementações; somente leitura sobre a evidência)
- Data: 2026-12-01 · Repositório em `22eeaea` (branch `fse-v1`)
- Evidência: `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\` (ledger principal `manifest\route_smoke\budget.sqlite3`, ledgers de reenvio `fse2\retry_ledgers\pass{1,2,3}.sqlite3`, `fse2\cache`, `fse2\cache_rejected`, `fse2\predictions`, `fse2\evaluations`, `fse2\tables`, `fse2\logs`, `fse3\tables\economics_*.csv`)
- Scripts próprios do auditor (scratch, fora do repositório): `audit_c.py`, `probe2.py`, `probe3.py`, `freeze.py`, `freeze2.py`, `paid.py` em `C:\Users\leand\AppData\Local\Temp\claude\143cdfa121a75b16\47298c27-3ec9-4dac-8558-7e52a017a32d\scratchpad\audit_c\`; resultado bruto em `audit_c_result.json` no mesmo diretório.
- Os ledgers foram abertos com `file:...?mode=ro`; a verificação pela API do ledger (`FseBudgetLedger.verify_chain`, que abre `BEGIN IMMEDIATE`) rodou sobre **cópias** em scratch. O `.env` não foi aberto.

## Veredito: **PASS** (com 1 observação MÉDIA de desenho de controle e observações BAIXAS/informativas)

Nenhum achado compromete a integridade das cadeias, a contabilização dos gastos, o respeito aos tetos, a identidade dos modelos ou a completude 594/594. Os achados abaixo pedem correções de documentação/rotulagem e um endurecimento de controle para execuções futuras; nenhum exige refazer o replay.

## Números-chave

| Item | Observado | Referência |
|---|---|---|
| Cadeias de hash (4 ledgers) | íntegras: main 2.928 eventos, pass1 1, pass2 32, pass3 7 | API `verify_chain` = ok **e** recomputação independente sem quebra |
| Reservas abertas (`RESERVED`) | **0** em todos os ledgers | — |
| Chaves pagas distintas | 1.172 no cache = 1.172 nos ledgers | 0 chamadas fora do ledger, 0 linhas de ledger sem cache |
| Envios HTTP DeepSeek | 599 (586 main + 11 pass2 + 2 pass3) | 588 com custo reportado + 11 HTTP 429 sem usage |
| Envios HTTP Jev | 586 (585 chaves do replay, incluindo a do smoke 1, + smoke 10 dias) | — |
| DeepSeek: soma independente de `usage.cost` nas respostas | **US$ 0,25417454048** | ledger SETTLED + estimativa smoke‑2 = US$ 0,254174673 (diferença = arredondamento D-36) |
| DeepSeek: comprometido no ledger (todos) | US$ 0,265174673 | inclui 11 × US$ 0,001 de estimativa para os 429 |
| DeepSeek: estimativa tarifária (tokens × promo 0,098/0,294) | US$ 0,3699 (todos os envios); US$ 0,3681 em `economics_summary` (585 chaves únicas) | preço de lista 0,20/0,60: US$ 0,7550 |
| Jev: estimativa tarifária (7.664.949 tokens de entrada × US$ 0,042/M, saída grátis) | **US$ 0,321928** (586 envios) | ledger retém **US$ 1,573137744** como UNKNOWN_COST (≈ 4,9× a tarifa) |
| Comprometido combinado por rota | Jev 1,573137744 · DeepSeek 0,265174673 | ≤ US$ 2,00 por rota |
| Comprometido global combinado | **US$ 1,838312417** | ≤ US$ 4,00 |
| Arredondamento D-36 (teto a 1e-9) | +US$ 1,3232e-7 total em 587 liquidações; 576 arredondadas; máx. 9,6e-10 | 0 divergências entre `settled_nano` e ⌈custo reportado⌉ |
| Reenvios idênticos | 13 = 11 HTTP 429 (D-37/D-38, pass2) + 2 CONTENT_COVERAGE (D-39, pass3) | `body_sha256` e `configuration_sha256` idênticos 13/13 |
| Commits / avaliações | 594/594 e 594/594 | envelopes e avaliações com sha256 verificado, 0 problemas |
| Testes `tests/fse` | 789 passed, 1 skipped | exit 0 |
| Artefatos congelados | 71/71 hashes conferem (50 do freeze + 21 do adendo V2) | — |

## 1. Ledgers: cadeia, reservas, consistência com o cache

- **Cadeia de hash.** Para cada ledger recomputei, de forma independente, `row_hash = sha256(canonical_json({id, prev_hash, at_utc, kind, route, component, request_key, run_id, status, reserved_usd, settled_usd, detail}))` com gênese `0×64`, ids consecutivos e encadeamento `prev_hash`. Nenhuma quebra. A API do próprio ledger (`verify_chain`, que também reexecuta a projeção `reservations`) retornou `ok=True` nos quatro (2.928 / 1 / 32 / 7 eventos). Os quatro têm a mesma configuração congelada (fingerprint de autorização `b4d78903…`, política `c8706a60…`, tetos 2/2/4 USD).
- **Reservas fechadas.** 0 linhas `RESERVED`. Main: Jev 586 UNKNOWN_COST; DeepSeek 574 SETTLED + 12 UNKNOWN_COST (11 HTTP 429 reduzidos a US$ 0,001 por `reconcile_unknown_estimate` em D-37, e o smoke de 10 dias `5c6abf12…`, mantido UNKNOWN_COST com estimativa = custo reportado arredondado para cima, US$ 0,000513971). pass2: 11 SETTLED; pass3: 2 SETTLED; pass1: só o evento `open` (interrompido antes de qualquer chamada, como diz D-38).
- **Eventos main:** `open` 1, `reserve` 1.172, `settle` 1.172, `reconcile` 565 (D-36), `estimate_reconcile` 13, `refused` 5 (1 `DUPLICATE_REQUEST_KEY` — D-35, A2-R1 L1; 4 `COMPONENT_CAP` DeepSeek). Recusas não geram envio (o marcador de tentativa é removido antes do POST).
- **Ledger ↔ cache ↔ commit.** Cada um dos 1.187 registros de chamada (585+585 em `fse2\cache`, 4 no smoke, 13 em `cache_rejected`) tem o corpo de request e a resposta presentes no armazenamento endereçado por conteúdo, com SHA-256 conferido, tamanho conferido, nome do arquivo = `request_key`, e `usage` do registro igual ao `usage` da resposta. 1.172 chaves distintas no cache = 1.172 chaves nos ledgers; nenhum registro de cache sem linha de ledger e nenhuma linha de ledger sem registro de cache. Nenhuma resposta órfã (1.173 respostas, 1.173 referenciadas). Os 1.188 `paid_requests` dos 594 commits apontam para registros VALID no cache, com `usage` idêntico, e todos têm linha de ledger. Status coerentes: todo Jev é UNKNOWN_COST; todo DeepSeek HTTP 200 está SETTLED pelo ⌈custo reportado⌉ (exceto o smoke‑2, ver acima); todo HTTP 429 está UNKNOWN_COST.
- As cópias D-35 (`6776f40a…`, `582bab0d…`) em `fse2\cache\calls` são byte-idênticas às do smoke.

## 2. Custos

- **DeepSeek (custo reportado pelo provedor, não fatura).** Soma independente de `usage.cost` nas respostas de todos os 588 envios cobrados: US$ 0,25417454048. Ledger: SETTLED main 0,250003684 + pass2 0,003362958 + pass3 0,000294060 + smoke‑2 0,000513971 = 0,254174673. A diferença de US$ 1,3252e-7 é integralmente o arredondamento para cima de D-36 (1,3232e-7 nas 587 linhas SETTLED + 2e-10 no smoke‑2). Nenhuma linha SETTLED diverge de ⌈custo×1e9⌉.
- **Gasto atribuível só ao replay FSE-2** (exclui os dois smokes do FSE-0): US$ 0,2532972. `economics_summary.csv` informa `observed_usd` = US$ 0,25287194408, que é a soma das respostas aceitas das 585 chaves únicas: inclui o smoke‑1 (US$ 0,000363384, pago no FSE-0) e exclui as 2 respostas CONTENT_COVERAGE cobradas (US$ 0,0007886256). Subestima o gasto do replay em US$ 0,000425 (0,17%) — ver C-5.
- **Observado vs. estimado DeepSeek.** Tokens das 585 chaves × tarifa promocional congelada = US$ 0,3681 (`economics_summary`); observado 0,2529 (≈ 69%), coerente com 1.212.032 tokens de entrada servidos de cache do provedor. A reserva por chamada (US$ 0,22) é ≈ 500× o custo médio observado (US$ 0,00043).
- **Jev (custo desconhecido; nenhuma fatura).** 7.664.949 tokens de entrada em 586 envios × US$ 0,042/M = US$ 0,321928 (`economics_summary`: 0,3213 para as 585 chaves únicas). O ledger mantém US$ 1,573137744 em risco: 584 × 0,002688 + 0,003 (reserva do smoke de 10 dias, nunca reduzida) + 0,000345744 (estimativa do smoke 1). A retenção é conservadora e o rótulo UNKNOWN_COST está correto.
- **Tetos.** Combinado (main + pass1 + pass2 + pass3): Jev 1,573137744 ≤ 2; DeepSeek 0,265174673 ≤ 2; global 1,838312417 ≤ 4. Confere com `fse2\ledger_totals_combined.json`. Pico do valor em risco no ledger principal (reprodução evento a evento): exatamente US$ 2,00 por rota e US$ 4,00 global durante o smoke do FSE-0 (eventos 2–5; ver C-2); nunca acima.
- **Chamadas fora do ledger:** nenhuma encontrada (ver §1).

## 3. Idempotência e cache

- **Duplicatas em `economics_summary` (9 por modelo)** = 594 unidades − 585 chaves únicas:
  - 7 vêm da lição 1: as 8 trajetórias (A1/A2/D1/D2 × R1/R2) têm histórico vazio, logo o request é byte-idêntico ao smoke 1 (`6776f40a…` Jev, `582bab0d…` DeepSeek), servido do cache (D-35). O ledger recusou o reenvio (`DUPLICATE_REQUEST_KEY`, evento 12) sem envio.
  - 2 vêm de A2-R1 e D2-R1 nas lições 29 e 45: a janela de 10 dias está **vazia** (0 eventos membros) e o timestamp de predição é o mesmo nas duas (5.648.400 s e 8.586.000 s), logo os requests Jev e DeepSeek são byte-idênticos e a segunda unidade é atendida pelo cache. B0–B3 e as duas predições pagas são iguais entre as trajetórias; só `P_FULL` difere (ver nota para a Auditoria A em C-9).
  - Em nenhum dos casos houve segundo envio: uma única linha de ledger por chave.
- **Reenvios.** Só 13 chaves aparecem em mais de um ledger: 11 (main + pass2, HTTP 429 `engine_overloaded`, sem usage) e 2 (main + pass3, HTTP 200 CONTENT_COVERAGE, cobradas US$ 0,0003935288 e 0,0003950968). Para as 13, `body_sha256` e `configuration_sha256` do registro rejeitado e do aceito são idênticos, e o registro aceito está VALID. Dentro de cada ledger a chave primária impede duplicatas. Os manifestos `cache_rejected\pass1` (11) e `pass3` (2) conferem; `pass2` arquivou 0.
- As 17 linhas `HTTP_429` do `commit_index` (11 unidades) incluem repetições do laço que só releram o registro REJECTED do cache. Não houve novo envio, como mostra o ledger (uma reserva por chave no main).

## 4. Identidade dos modelos

- 589 respostas DeepSeek HTTP 200 (588 envios + a cópia D-35): `model = deepseek/deepseek-v4.1-flash-1017`, `provider = DeepInfra` em 589/589; 0 desvios. Os 600 corpos de request DeepSeek têm `model` correto e o bloco `provider = {order:["deepinfra/fp8"], allow_fallbacks:false, require_parameters:true, data_collection:"deny", zdr:true}`. A quantização fp8 não aparece na resposta, só no roteamento exigido (C-7). `finish_reason = stop` em todas as respostas 200; 0 tokens de raciocínio.
- 587 respostas Jev: `model = jev-1.14.0` em 587/587; 0 desvios.

## 5. Contexto e janela

- Jev: máximo de 14.416 tokens de entrada por request (22,5% do limite de 64.000; maior corpo 44.946 bytes). DeepSeek: máximo de 5.866 tokens (0,56% de 1.048.576), saída sem truncamento (`stop` em todas).
- Janela `{"kind":"days","value":10}` em 594/594 corpos de commit; igual a `replay_contract.primary_window` no freeze e no adendo V2.

## 6. Falhas e recuperação

O `commit_index.jsonl` tem 971 linhas: 947 COMMITTED e 24 FAILED, em 18 unidades distintas. **As 18 unidades foram commitadas depois.**

| Falha | Linhas | Unidades | Resolução |
|---|---|---|---|
| `DUPLICATE_REQUEST_KEY` (A2-R1 L1) | 1 | 1 | D-35: cópia do cache do smoke; commit sem nova chamada |
| `COMPONENT_CAP` DeepSeek (A2-R1 L15–17; D2-R2 L2) | 4 | 4 | Recusa antes do envio; retenções de US$ 0,22 liberadas por D-36/D-37; commit depois |
| `ReplyRejected: HTTP_429` (A2-R2 L41/43/44/45/50/52; D2-R2 L8/13/24/26/29) | 17 | 11 | D-37 estimativa de US$ 0,001; D-38 reenvio idêntico no pass2, 11/11 recuperadas |
| `ReplyRejected: CONTENT_COVERAGE` (A1-R1 L18; D1-R2 L45) | 2 | 2 | D-39 liquidação pelo custo reportado; reenvio idêntico no pass3, 2/2 recuperadas |

- 594/594 envelopes de commit: `sha256 = sha256(canonical(body))`, bytes = `canonical({body, sha256})+"\n"`, `phase = PRIMARY_COMPLETE`, caminho coerente, `commit_sha256` e `destination_file_sha256` do índice iguais aos do arquivo, sem dígitos conflitantes.
- 594/594 avaliações: digest do corpo e bytes canônicos conferem; 594 linhas de índice com `prediction_sha256` igual ao commit retido.

## 7. Testes

`.\.venv\Scripts\python.exe -m pytest tests/fse -q -p no:cacheprovider`:

```
789 passed, 1 skipped in 116.32s (0:01:56)
```

Exit code 0, nenhuma falha. O único skip é `tests\fse\test_t2_generation.py:288` ("T1 calendars module has been delivered"), esperado.

## 8. Artefatos congelados

- `FSE0_FREEZE.json` SHA-256 `051ac023…ff02`, `FSE2_REPLAY_ADDENDUM_V2.json` `247fba69…0a90` e `FSE2_REPLAY_ADDENDUM.json` `b7385372…f292` conferem com seus `.sha256`.
- `generation_artifact_sha256` (50 arquivos) e `replay_contract.artifact_sha256` do adendo V2 (21 arquivos): **71/71 iguais à árvore de trabalho**.
- Como D-34 documenta, o `replay_contract.artifact_sha256` original do freeze está desatualizado só em `ledger/ledger.py` e `replay/paid_ledger.py`, e o adendo V2 substitui exatamente esses dois.

## Achados

**C-1 — MÉDIA (desenho de controle financeiro).** Os ledgers de reenvio do D-38 são arquivos novos e têm a mesma configuração do main, inclusive tetos cheios de US$ 2/rota e US$ 4 global. Cada ledger aplica o teto só ao próprio conteúdo, então o teto agregado entre main e reenvios não é garantido de forma atômica antes de cada chamada; ele só é verificado depois (`fse_ledger_totals.py`). Neste replay o risco não se materializou: pass2/pass3 comprometeram US$ 0,003657, com 1 worker e no máximo uma reserva de US$ 0,22 aberta, e o total combinado é US$ 1,838. Recomendação para execuções futuras: criar o ledger de reenvio com tetos iguais ao saldo restante do main (autorização derivada) ou usar um ledger único em que a geração de reenvio entre na chave. Registrar como limitação no bundle.

**C-2 — BAIXA.** O smoke do FSE-0 reservou US$ 2,00 (o teto inteiro da rota) para uma única chamada em cada rota (eventos 2 e 4). Por ~5 min o valor em risco ficou exatamente no teto (Jev UNKNOWN_COST de US$ 2,00 até a estimativa do evento 6; global US$ 4,00 no evento 4). Isso está dentro da regra (≤ teto) e declarado (`jev_smoke_unknown_reservation_usd = 2.00`), mas qualquer segunda reserva teria sido recusada nesse intervalo. Não há violação.

**C-3 — BAIXA (precisão / rotulagem).** É a limitação D-36 confirmada: o `paid_ledger.settle` congelado descarta custos com mais de 9 casas e 565 linhas foram liquidadas pelo `runner.py`, que não está congelado. O impacto monetário total é +US$ 1,3232e-7. A linha do smoke‑2 (`5c6abf12…`) continua UNKNOWN_COST e aparece em `ledger_totals_combined.json` como "tariff estimate", embora o valor seja o custo reportado arredondado. O rótulo é inconsistente e o impacto é nulo.

**C-4 — BAIXA (documentação).** D-36 fala em "3 recusas antes de qualquer envio". O ledger tem 4 `COMPONENT_CAP`: eventos 67, 70 e 72 (16:00:38–39) e o evento 687 (16:09:45, D2-R2 L2). O último foi causado pelas retenções de US$ 0,22 dos 429 antes da estimativa D-37 (16:11:29). Não houve envio e a unidade foi commitada. Corrigir D-36/D-37.

**C-5 — BAIXA (economia).** `economics_summary.observed_usd` do DeepSeek (US$ 0,25287) não é o gasto do replay: inclui o smoke‑1 e omite as 2 respostas CONTENT_COVERAGE cobradas. O gasto do replay é US$ 0,25330 e o gasto total reportado em todos os envios é US$ 0,25417. A diferença é de 0,17%. Rotular a coluna como "custo das respostas aceitas por chave única" ou acrescentar uma linha de reconciliação.

**C-6 — INFORMATIVA.** O custo Jev é desconhecido por construção. A tarifa estimada é US$ 0,3219 e o ledger retém US$ 1,5731. Qualquer afirmação de custo Jev no artigo deve usar a estimativa tarifária rotulada como tal, nunca como observado.

**C-7 — INFORMATIVA.** A identidade fp8 é garantida pelo roteamento exigido no request (`order: deepinfra/fp8`, `allow_fallbacks: false`), não pela resposta, que informa só `provider: DeepInfra`.

**C-8 — INFORMATIVA.** Os caminhos de controle financeiro e reenvio (`replay/runner.py`, `scripts/fse_reconcile_rejected.py`, `scripts/fse_replay_retry_rejected.ps1`, `scripts/fse_ledger_totals.py`) não estão nas listas de artefatos congelados. Eles só tocam contabilidade e orquestração (prompts, modelos e janela estão congelados e conferem), mas o bundle final deve fixar seus SHA-256.

**C-9 — NOTA para a Auditoria A (fora do escopo C).** Nas unidades A2-R1/D2-R1 L29/L45 a janela de 10 dias está vazia e B0–B3 e os competidores recebem entradas idênticas, mas `P_FULL` difere entre as trajetórias. Isso indica que P vê o histórico completo, e não a janela. Confirmar que essa assimetria é a especificada no desenho.
